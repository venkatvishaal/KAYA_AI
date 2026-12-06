"""Runs a job: plan once, then execute steps in order, stopping safely for approvals, questions and outages.

`advance()` can be called any number of times (after an approval, an event or a restart). State comes only
from the event log, and every side effect goes through the idempotent executor, so nothing is done twice.
"""
import json
import re
import secrets
from dataclasses import replace
from types import UnionType
from typing import Union, get_args, get_origin
from datetime import datetime

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from amber import llm, project_data, tools
from amber.conductor import conflicts, context, planner, refs, registry, report, router
from amber.core import approvals, executor, store
from amber.schemas import Plan
from amber.tools.base import ToolContext, ToolInputError, ToolUnavailable
from specialists.common import extract

MAX_FOR_EACH = 50
WAIT = object()


class _Halt(Exception):
    def __init__(self, status: str):
        self.status = status


class DraftOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str

    @model_validator(mode="before")
    @classmethod
    def _any_text_field(cls, data):
        # Models split drafts across fields ({"title", "body"} or {"text": "heading:", "items": [...]});
        # keep all of it, in order, so the draft isn't reduced to a heading.
        if isinstance(data, dict):
            parts = []
            for v in data.values():
                if isinstance(v, str) and v.strip():
                    parts.append(v.strip())
                elif isinstance(v, list):
                    parts += [x if isinstance(x, str) else " - ".join(str(y) for y in x.values()) if isinstance(x, dict)
                              else json.dumps(x) for x in v]
            if parts:
                return {"text": "\n".join(parts)}
        return data


def _job_meta(conn, run_id: str, job_id: str) -> dict:
    ev = next(e for e in store.events_for(conn, run_id, job_id) if e.type == "JobSubmitted")
    return ev.payload


def submit_job(conn, run_id: str, project: str, job_text: str, sim_time: datetime, via: str = "mcp",
               draft: "planner.PlanDraft | None" = None) -> str:
    """Create a job, plan it, check context, and run as far as it can go. `draft` skips the LLM (tests)."""
    data = project_data.load(project)
    job_id = f"J-{secrets.token_hex(3)}"
    perms = planner.permissions(job_text)
    store.append(conn, run_id, job_id, "JobSubmitted",
                 {"goal": job_text, "project": project, "via": via, "permissions": perms}, sim_time)
    try:
        if draft is None:
            plan, meta = planner.plan(job_id, job_text, data, sim_time)
        else:
            plan, meta = planner.build_plan(job_id, job_text, draft), {"model": "provided"}
    except (planner.PlanError, llm.LLMError) as e:
        _ask(conn, run_id, job_id, f"I couldn't plan this job: {e}", "planning failed", sim_time)
        return job_id
    store.append(conn, run_id, job_id, "PlanCreated", {"plan": plan.model_dump(mode="json"), "llm": meta}, sim_time)
    questions = context.missing_context(plan, data)
    for q in questions:
        _ask(conn, run_id, job_id, q, "missing context", sim_time)
    if not questions:
        advance(conn, run_id, job_id, sim_time)
    return job_id


def _ask(conn, run_id, job_id, text, why, sim_time) -> None:
    store.append(conn, run_id, job_id, "QuestionAsked",
                 {"question_id": f"Q-{secrets.token_hex(3)}", "text": text, "why": why}, sim_time)


def status(conn, run_id: str, job_id: str) -> str:
    s = store.rebuild_state(conn, run_id, job_id)
    if s["status"] == "completed":
        return "completed"
    if s["questions_open"]:
        return "waiting_human"
    if s["approvals_pending"]:
        return "waiting_approval"
    if any(v == "failed" for v in s["steps"].values()):
        return "failed"
    plan_ids = [st["step_id"] for st in (s["plan"] or {}).get("steps", [])]
    if plan_ids and all(s["steps"].get(i) in ("done", "skipped") for i in plan_ids):
        return "waiting_event"
    return "running"


def advance(conn, run_id: str, job_id: str, sim_time: datetime) -> str:
    """Run every step that can run now. Returns the job status."""
    s = store.rebuild_state(conn, run_id, job_id)
    if s["status"] == "completed":
        return "completed"
    if s["questions_open"] or s["plan"] is None:
        return "waiting_human"
    meta = _job_meta(conn, run_id, job_id)
    data = project_data.load(meta["project"])
    plan = Plan.model_validate(s["plan"])
    results = dict(s["results"])
    ctx = ToolContext(conn=conn, run_id=run_id, job_id=job_id, data=data, sim_time=sim_time,
                      preapproved_external=meta["permissions"]["may_send_email"])
    for step in plan.steps:
        if s["steps"].get(step.step_id) in ("done", "skipped"):
            continue
        st = _run_step(ctx, step, results, meta)
        if st not in ("done", "skipped"):
            return st
        s["steps"][step.step_id] = st
    from amber.conductor import followups
    if followups.open_threads(conn, run_id, job_id):
        return "waiting_event"
    rep = report.build(conn, run_id, job_id)
    store.append(conn, run_id, job_id, "JobCompleted", {"report": rep.model_dump(mode="json")}, sim_time)
    return "completed"


def _run_step(ctx: ToolContext, step, results: dict, meta: dict) -> str:
    conn, run_id, job_id, t = ctx.conn, ctx.run_id, ctx.job_id, ctx.sim_time
    store.append(conn, run_id, job_id, "StepStarted", {"step_id": step.step_id, "target": step.target}, t)
    try:
        if step.for_each:
            items = refs.resolve(step.for_each, results)
            if not isinstance(items, list):
                raise refs.RefError(f"for_each {step.for_each} is not a list")
            outs, waiting = [], False
            for item in items[:MAX_FOR_EACH]:
                r = _exec(ctx, step, refs.resolve(step.inputs, results, item), meta)
                if r is WAIT:
                    waiting = True  # keep going: request every approval in one pass
                else:
                    outs.append(r)
            if waiting:
                return "waiting_approval"
            result = {"items": outs, "count": len(outs)}
        else:
            r = _exec(ctx, step, refs.resolve(step.inputs, results), meta)
            if r is WAIT:
                return "waiting_approval"
            result = r
    except refs.RefNone as e:  # e.g. no acceptable vendor -> nothing to order
        store.append(conn, run_id, job_id, "StepCompleted",
                     {"step_id": step.step_id, "skipped": True, "result": {"skipped": str(e)}}, t)
        return "skipped"
    except refs.RefError as e:  # the plan points at something that doesn't exist: fail loudly, never skip
        store.append(conn, run_id, job_id, "StepFailed", {"step_id": step.step_id, "error": f"bad reference: {e}"}, t)
        return "failed"
    except ToolUnavailable as e:
        store.append(conn, run_id, job_id, "StepFailed", {"step_id": step.step_id, "error": str(e), "retry": True}, t)
        return "retry_later"
    except approvals.NoApproverAvailable as e:
        store.append(conn, run_id, job_id, "StepFailed", {"step_id": step.step_id, "error": str(e)}, t)
        _ask(conn, run_id, job_id, f"Nobody available can approve step {step.step_id}: {e}. Who should?", "escalation", t)
        return "waiting_human"
    except (ToolInputError, ValidationError, router.SpecialistError, llm.LLMError, executor.ActionGaveUp,
            ValueError) as e:
        store.append(conn, run_id, job_id, "StepFailed",
                     {"step_id": step.step_id, "error": f"{type(e).__name__}: {str(e)[:300]}"}, t)
        return "failed"
    results[step.step_id] = result
    store.append(conn, run_id, job_id, "StepCompleted", {"step_id": step.step_id, "result": result}, t)
    return "done"


def _exec(ctx: ToolContext, step, args: dict, meta: dict):
    if step.kind == "specialist":
        return _specialist(ctx, step.target.removeprefix("specialist."), args, meta)
    if step.kind == "internal":
        return _internal(ctx, step.target, args)
    return _tool(ctx, step.target, args)


def _specialist(ctx: ToolContext, name: str, args: dict, meta: dict) -> dict:
    args = unwrap_ids(registry.specialist_input_model(name), args)
    request = {**{k: v for k, v in args.items() if v is not None}, "project": meta["project"]}
    if name in ("bid_leveling", "schedule_risk"):
        request.setdefault("as_of", ctx.sim_time.date().isoformat())
    if name == "bid_leveling":
        changes = {e.payload["vendor_id"]: {"amount_usd": e.payload["new_amount_usd"], "source": e.payload.get("email_id")}
                   for e in store.events_for(ctx.conn, ctx.run_id, "SIM")
                   if e.type == "ExternalEventReceived" and e.payload.get("type") == "price_change"}
        if changes:
            request["price_overrides"] = {**changes, **request.get("price_overrides", {})}
    if name == "schedule_risk":  # use this run's live log and POs, not the original CSVs
        request["submittals"] = tools.call(ctx, "submittal_log.query", {})["rows"]
        request["purchase_orders"] = tools.call(ctx, "purchase_orders.query", {})["rows"]
        for r in request["submittals"]:
            for k in ("days_late", "vendor_email", "vendor_name"):
                r.pop(k, None)
    store.append(ctx.conn, ctx.run_id, ctx.job_id, "SpecialistCalled", {"specialist": name, "via": meta["via"]},
                 ctx.sim_time)
    r = router.call_specialist(name, request, via=meta["via"])
    store.append(ctx.conn, ctx.run_id, ctx.job_id, "SpecialistReturned",
                 {"specialist": name, "confidence": r["confidence"], "needs_human": r["needs_human"],
                  "reason": r.get("reason_for_human"), "recommendation": r.get("recommendation"),
                  "model": r["model"], "cost_usd": r["cost_usd"], "latency_ms": r["latency_ms"]}, ctx.sim_time)
    if r["needs_human"]:
        store.append(ctx.conn, ctx.run_id, ctx.job_id, "ConflictDetected",
                     {"rule_id": "needs_human", "specialist": name,
                      "message": f"{name}: {r.get('reason_for_human') or 'low confidence'}"}, ctx.sim_time)
    return r


def _internal(ctx: ToolContext, target: str, args: dict) -> dict:
    model = registry.INTERNAL[target][1]
    inp = model.model_validate(args)
    if target == "conductor.evaluate_award":
        pkg = next((p for p in ctx.data.project.packages if p.package_id == inp.package_id), None)
        if pkg is None:
            raise ToolInputError(f"unknown package {inp.package_id}")
        ev = conflicts.evaluate_award(pkg, inp.bid_leveling, inp.spec_compliance, inp.lead_time,
                                      as_of=ctx.sim_time.date())
        for e in ev["escalations"]:
            store.append(ctx.conn, ctx.run_id, ctx.job_id, "ConflictDetected",
                         {k: e[k] for k in ("rule_id", "vendor_id", "message")}, ctx.sim_time)
        return ev
    if target == "conductor.draft_text":
        data = inp.context if isinstance(inp.context, str) else json.dumps(inp.context, default=str)
        out, m = extract(DraftOut, "draft_text", [], extra=f"Task: {inp.instruction}\n\n<data>\n{data[:30000]}\n</data>")
        return {"text": out.text, "status": "draft - needs review", "needs_human": True, "model": m.get("model"),
                "citations": draft_citations(out.text, data)}
    raise ToolInputError(f"unknown internal step {target}")


def draft_citations(text: str, data: str) -> list[dict]:
    """The draft's [source] references that point at an id or file present in its input data; others are dropped."""
    out, seen = [], set()
    for group in re.findall(r"\[([^\[\]]{1,200})\]", text):
        for ref in filter(None, (r.strip() for r in re.split(r"[,;]", group))):
            sid, _, loc = ref.partition(" ")
            key = sid.split("#")[-1]
            if sid in seen or len(key) < 3 or not re.search(rf"(?<![\w-]){re.escape(key)}(?![\w-])", data):
                continue
            seen.add(sid)
            out.append({"source_type": "file" if sid.lower().endswith(".pdf") else "row", "source_id": sid,
                        "locator": loc.strip()[:100] or None, "quote": None})
    return out[:10]


def _wants_str(annotation) -> bool:
    return annotation is str or (get_origin(annotation) in (Union, UnionType) and str in get_args(annotation))


def _find_key(value, key: str, depth: int = 0) -> list[str]:
    if depth > 3:
        return []
    if isinstance(value, dict):
        hits = [value[key]] if isinstance(value.get(key), str) else []
        return hits + [h for v in value.values() if isinstance(v, (dict, list)) for h in _find_key(v, key, depth + 1)]
    if isinstance(value, list):
        return [h for v in value for h in _find_key(v, key, depth + 1)]
    return []


def unwrap_ids(model, args: dict) -> dict:
    """A plan sometimes passes a whole step result ("$s1") where a string id is expected ("$s1.item.item_id").
    Take the value of that same field name from inside it, only when exactly one distinct value exists;
    anything ambiguous is left as is and fails validation visibly."""
    out = dict(args)
    for name, field in model.model_fields.items():
        v = out.get(name)
        if isinstance(v, (dict, list)) and _wants_str(field.annotation):
            found = set(_find_key(v, name))
            if len(found) == 1:
                out[name] = found.pop()
    return out


def _tool(ctx: ToolContext, name: str, args: dict):
    tool = tools.get(name)
    args = unwrap_ids(tool.input_model, args)
    inp = tool.input_model.model_validate(args)
    if executor.needs_approval(tool.risk, ctx.preapproved_external):
        key = tool.key_for(ctx, inp)
        row = approvals.find(ctx.conn, ctx.run_id, key)
        if row is None:
            amount = getattr(inp, tool.amount_field) if tool.amount_field else None
            open_issues = [e.payload["message"] for e in store.events_for(ctx.conn, ctx.run_id, ctx.job_id)
                           if e.type == "ConflictDetected"]
            summary = describe_action(ctx, name, args) + (" | Open issues: " + " | ".join(open_issues[:6]) if open_issues else "")
            approvals.request(ctx.conn, ctx.run_id, ctx.job_id, key, summary[:2000], amount, ctx.data.people,
                              ctx.data.project.approval_limits_usd, ctx.sim_time)
            return WAIT
        if row["status"] == "pending":
            return WAIT
        if row["status"] == "rejected":
            return {"skipped": f"rejected by {row['decided_by']}: {row['reason'] or 'no reason given'}"}
        ctx = replace(ctx, approval_id=row["approval_id"])
    return tools.call(ctx, name, args)


def describe_action(ctx: ToolContext, name: str, args: dict) -> str:
    """What the approver is asked to allow, in plain words (not raw JSON)."""
    vendors = {v.vendor_id: v.name for v in ctx.data.vendors}
    if name == "purchase_orders.issue":
        return (f"Issue a purchase order to {args.get('vendor_id')} {vendors.get(args.get('vendor_id'), '')} for "
                f"USD {float(args.get('amount_usd') or 0):,.0f} (item {args.get('item_id')}, package {args.get('package_id')}), "
                f"promised delivery {args.get('promised_date')}. Basis: {args.get('basis', '')}")[:900]
    if name == "mailbox.send":
        return f"Send an email to {', '.join(args.get('to', []))} on thread {args.get('thread_id')}: \"{args.get('subject', '')}\""
    shown = "; ".join(f"{k}: {v}" for k, v in args.items() if k not in ("body",))
    return f"{name}: {shown}"[:600]
