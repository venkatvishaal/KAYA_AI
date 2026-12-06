"""Job report (docs/DESIGN.md §10) built from the event log; every outcome carries citations. No LLM."""
import re

from amber.core import store
from amber.core.log import sim_label
from amber.schemas import ActionRecord, Citation, Finding, Plan, Report


def _findings_from(result: dict) -> list[Finding]:
    out = []
    for f in result.get("findings", []):
        try:
            out.append(Finding.model_validate(f))
        except Exception:  # a malformed finding is dropped, never shown without its citations
            continue
    return out


def build(conn, run_id: str, job_id: str) -> Report:
    s = store.rebuild_state(conn, run_id, job_id)
    events = store.events_for(conn, run_id, job_id)
    plan = Plan.model_validate(s["plan"]) if s["plan"] else None
    outcomes: list[Finding] = []
    for step in (plan.steps if plan else []):
        r = s["results"].get(step.step_id)
        if not isinstance(r, dict):
            continue
        if step.kind == "specialist":
            keep = [f for f in _findings_from(r)
                    if f.status != "ok" or r.get("specialist") == "schedule_risk"]
            outcomes += keep
        elif step.target == "conductor.evaluate_award":
            seen, cites = set(), []
            for cand in r["candidates"]:  # one citation per rejected/flagged vendor is enough here; details are below
                for f in cand["findings"][:1]:
                    for c in f.get("citations", [])[:1]:
                        if c["source_id"] not in seen:
                            seen.add(c["source_id"])
                            cites.append(Citation.model_validate(c))
            cites = cites[:3]
            cites = cites or [Citation(source_type="file", source_id=c["path"]) for c in r["candidates"] if c.get("path")]
            outcomes.append(Finding(claim=r["summary"], value={"chosen_vendor_id": r["chosen_vendor_id"],
                                                               "po_args": r["po_args"]},
                                    confidence=0.9, status="conflict" if r["needs_human"] else "ok", citations=cites))
        elif step.target == "conductor.draft_text":
            outcomes.append(Finding(claim=f"Draft for review: {r['text'][:3000]}", confidence=0.5, status="unknown",
                                    citations=[Citation.model_validate(c) for c in r.get("citations", [])]))

    approved_by = {e.payload["key"]: e.payload["by"] for e in events if e.type == "ApprovalGranted"}
    actions = [ActionRecord(action=f"{e.payload['action']} -> {e.payload['target']}", key=e.payload["key"],
                            approved_by=approved_by.get(e.payload["key"]), sim_time=e.sim_time)
               for e in events if e.type == "ActionCompleted"]
    open_items = [f"Waiting for {a['routed_to']} ({a['role']}) to approve: {a['summary'][:300]}"
                  for a in s["approvals_pending"].values()]
    open_items += [f"Question: {q['text']}" for q in s["questions_open"].values()]
    # An issue listed in an approval request that was then granted has been seen and accepted by that person.
    granted = {e.payload["approval_id"]: e.payload["by"] for e in events if e.type == "ApprovalGranted"}
    shown_in = {e.payload["approval_id"]: e.payload["summary"] for e in events if e.type == "ApprovalRequested"}
    for c in s["conflicts"]:
        ack = next((f"acknowledged by {granted[a]} in {a}" for a, summ in shown_in.items()
                    if a in granted and c["message"] in summ), None)
        open_items.append(f"Escalation ({c.get('rule_id')}): {c['message']}" + (f" - {ack}" if ack else ""))
    open_items += [f"Step {sid} failed" for sid, st in s["steps"].items() if st == "failed"]

    sends = sum(1 for a in actions if a.action.startswith("mailbox.send"))
    pos = sum(1 for a in actions if a.action.startswith("purchase_orders.issue"))
    at_risk = [f.claim.split(":")[0] for f in outcomes if isinstance(f.value, dict) and f.value.get("at_risk")]
    parts = [f"{len([v for v in s['steps'].values() if v in ('done', 'skipped')])} of "
             f"{len(plan.steps) if plan else 0} steps done"]
    if sends:
        parts.append(f"{sends} email(s) sent")
    if pos:
        parts.append(f"{pos} PO(s) issued")
    if at_risk:
        parts.append("schedule at risk: " + ", ".join(at_risk))
    if s["approvals_pending"]:
        parts.append(f"{len(s['approvals_pending'])} approval(s) pending")
    unacked = [o for o in open_items if o.startswith("Escalation") and "acknowledged by" not in o]
    if unacked:
        parts.append(f"{len(unacked)} issue(s) for a person")
    return Report(job_id=job_id, summary="; ".join(parts) + ".", outcomes=outcomes, actions_taken=actions,
                  open_items=open_items)


def _subject(claim: str) -> str:
    """Group findings by what they are about: a vendor or item id, the award decision, or the draft."""
    if claim.startswith("Award ") or claim.startswith("No acceptable vendor"):
        return "Award decision"
    if claim.startswith("Draft for review"):
        return "Draft"
    return claim.split(" ", 1)[0].rstrip(":")


def next_steps(s: dict, r: Report, limit: int = 5) -> list[str]:
    """The few things a person should do now, most urgent first."""
    steps = [f"Approve or reject {aid} (routed to {a['routed_to']}): {a['summary'].split(' | ')[0][:200]}"
             for aid, a in s["approvals_pending"].items()]
    steps += [f"Answer: {q['text'][:200]}" for q in s["questions_open"].values()]
    steps += [re.sub(r"^Escalation \([^)]*\):\s*", "", o)[:200] for o in r.open_items
              if o.startswith("Escalation") and "acknowledged by" not in o and "(needs_human)" not in o]
    for res in s["results"].values():
        if isinstance(res, dict) and res.get("specialist") == "schedule_risk":
            steps += [f"{i['item_id']}: {i['actions'][0]}" for i in res["data"]["items"] if i["at_risk"] and i["actions"]]
    steps += [f"Look at failed step {sid}" for sid, st in s["steps"].items() if st == "failed"]
    return list(dict.fromkeys(steps))[:limit]


def _cite(c: Citation) -> str:
    return f"[{c.source_id}{' ' + c.locator if c.locator else ''}]"


def markdown(conn, run_id: str, job_id: str) -> str:
    r = build(conn, run_id, job_id)
    sim_start = store.get_run(conn, run_id)["sim_start"]
    s = store.rebuild_state(conn, run_id, job_id)
    lines = [f"# Job {job_id}", "", f"**Job:** {s['goal']}", "", f"**Summary:** {r.summary}", "", "## What to do now"]
    lines += [f"- {x}" for x in next_steps(s, r)] or ["- Nothing: the job is done."]
    lines += ["", "## Findings"]
    groups: dict[str, list[Finding]] = {}
    for f in r.outcomes:
        groups.setdefault(_subject(f.claim), []).append(f)
    for subject, fs in groups.items():
        lines += ["", f"### {subject}"]
        # sources a draft already names in its own text aren't printed twice (they stay in the JSON report)
        lines += [f"- ({f.status}, confidence {f.confidence:.2f}) {f.claim} "
                  + " ".join(_cite(c) for c in f.citations if c.source_id not in f.claim) for f in fs]
    if not groups:
        lines.append("- none")
    lines += ["", "## Actions taken"]
    lines += [f"- {sim_label(sim_start, a.sim_time)}: {a.action}" + (f" (approved by {a.approved_by})" if a.approved_by else "")
              for a in r.actions_taken] or ["- none"]
    lines += ["", "## Open items"] + ([f"- {o}" for o in r.open_items] or ["- none"])
    if s["plan"]:
        lines += ["", "## Plan"] + [f"- {st['step_id']} {st['target']}: {s['steps'].get(st['step_id'], 'pending')}"
                                    f" - {st.get('why', '')}" for st in s["plan"]["steps"]]
    return "\n".join(lines)
