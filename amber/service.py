"""Job operations shared by the MCP server and the dashboard, so both behave the same way.

Every function validates its inputs (SECURITY.md §4) and returns plain JSON-able dicts.
"""
import json
from datetime import datetime, time

from amber import project_data
from amber.conductor import planner, registry, report, runner
from amber.core import approvals, log, store
from amber.sim.clock import day_label
from amber.sim.replayer import SIM_JOB, Simulator

MAX_JOB_CHARS = 4000


class ServiceError(ValueError):
    """A short, safe message for the caller."""


# ---------- lookups ----------

def _run(conn, run_id: str) -> dict:
    try:
        return store.get_run(conn, run_id)
    except KeyError:
        raise ServiceError(f"unknown run {run_id}") from None


def _is_sim(run: dict) -> bool:
    return "sim" in json.loads(run["note"] or "{}") if (run["note"] or "").startswith("{") else False


def _job(conn, run_id: str, job_id: str) -> None:
    _run(conn, run_id)
    if job_id == SIM_JOB or job_id not in jobs(conn, run_id):
        raise ServiceError(f"unknown job {job_id} in run {run_id}")


def _now(conn, run_id: str) -> datetime:
    run = _run(conn, run_id)
    if _is_sim(run):
        return Simulator.resume(conn, run_id).now
    last = [e.sim_time for e in store.events_for(conn, run_id)]
    return max(last, default=datetime.combine(run["sim_start"], time(9, 0)))


def runs(conn, limit: int = 30) -> list[dict]:
    """Recent runs (test runs hidden), labelled with their first job's text."""
    rows = conn.execute(
        "SELECT r.run_id, r.project, r.created, r.note, (SELECT e.payload->>'goal' FROM events e WHERE e.run_id = r.run_id"
        " AND e.type = 'JobSubmitted' ORDER BY e.id LIMIT 1) AS goal FROM runs r"
        " WHERE r.note IS DISTINCT FROM 'pytest' ORDER BY r.created DESC LIMIT %s", (limit,))
    return [{"run_id": r["run_id"], "project": r["project"], "created": r["created"].strftime("%Y-%m-%d %H:%M"),
             "simulated": _is_sim(r), "job": (r["goal"] or "")[:70]} for r in rows]


def jobs(conn, run_id: str) -> list[str]:
    return list(dict.fromkeys(e.job_id for e in store.events_for(conn, run_id) if e.type == "JobSubmitted"))


# ---------- views ----------

def job_view(conn, run_id: str, job_id: str) -> dict:
    _job(conn, run_id, job_id)
    s = store.rebuild_state(conn, run_id, job_id)
    rep = report.build(conn, run_id, job_id)
    return {
        "run_id": run_id, "job_id": job_id, "job": s["goal"], "status": runner.status(conn, run_id, job_id),
        "summary": rep.summary,
        "steps": [{"step_id": st["step_id"], "target": st["target"], "risk": st["risk"],
                   "status": s["steps"].get(st["step_id"], "pending"), "why": st.get("why", "")}
                  for st in (s["plan"] or {}).get("steps", [])],
        "pending_approvals": [_approval(a) for a in approvals.list_pending(conn, run_id, job_id)],
        "questions": [{"question_id": q, **{k: v[k] for k in ("text", "why")}} for q, v in s["questions_open"].items()],
        "open_items": rep.open_items,
        "sim_time": s["last_sim_time"].isoformat() if s["last_sim_time"] else None,
        "sim_label": day_label(_run(conn, run_id)["sim_start"], s["last_sim_time"]) if s["last_sim_time"] else None,
    }


def _approval(a: dict) -> dict:
    return {"approval_id": a["approval_id"], "job_id": a["job_id"], "routed_to": a["routed_to"],
            "role": a["requested_role"], "amount_usd": float(a["amount_usd"]) if a["amount_usd"] is not None else None,
            "summary": a["summary"], "route_reason": a["route_reason"]}


def list_approvals(conn, run_id: str) -> list[dict]:
    _run(conn, run_id)
    return [_approval(a) for a in approvals.list_pending(conn, run_id)]


def get_report(conn, run_id: str, job_id: str) -> dict:
    _job(conn, run_id, job_id)
    return {"report": report.build(conn, run_id, job_id).model_dump(mode="json"),
            "markdown": report.markdown(conn, run_id, job_id)}


def get_log(conn, run_id: str, job_id: str | None = None) -> list[str]:
    _run(conn, run_id)
    if job_id:
        _job(conn, run_id, job_id)
    return log.render(conn, run_id, job_id)


def capabilities() -> list[dict]:
    return [{k: c[k] for k in ("name", "risk", "description")} for c in registry.capabilities()]


# ---------- actions ----------

def submit(conn, job: str, project: str = "alpha", events: list[str] | None = None, via: str = "mcp",
           plan: dict | None = None, until: str | None = None) -> dict:
    """Start a job. With `events`, it runs in a simulated run (call advance_clock to move time).
    `plan` (optional) is a ready plan in PlanDraft form for demos and tests; it is validated like an LLM plan."""
    job = (job or "").strip()
    if not job or len(job) > MAX_JOB_CHARS:
        raise ServiceError(f"job text must be 1-{MAX_JOB_CHARS} characters")
    try:
        data = project_data.load(project)
    except (ValueError, FileNotFoundError) as e:
        raise ServiceError(str(e)) from None
    if via not in ("mcp", "direct"):
        raise ServiceError("via must be 'mcp' or 'direct'")
    draft = planner.PlanDraft.model_validate(plan) if plan is not None else None
    if events:
        for name in events:
            try:
                project_data.load_events(project, name)
            except (ValueError, FileNotFoundError):
                raise ServiceError(f"unknown event stream {name!r}") from None
        sim = Simulator.new(conn, project, events, via=via)
        job_id = sim.start_job(job, at="day 1 09:00", draft=draft)
        if until:
            sim.advance_to(until)
        run_id, conn = sim.run_id, sim.conn
    else:
        now = datetime.combine(data.project.sim_start, time(9, 0))
        run_id = store.new_run(conn, project, data.project.sim_start, note="service")
        job_id = runner.submit_job(conn, run_id, project, job, now, via=via, draft=draft)
    return job_view(conn, run_id, job_id)


def _continue(conn, run_id: str, job_id: str):
    """Let the job run on; returns the connection to keep using (a simulated restart replaces it)."""
    run = _run(conn, run_id)
    if _is_sim(run):
        sim = Simulator.resume(conn, run_id)
        sim.tick()
        return sim.conn
    runner.advance(conn, run_id, job_id, _now(conn, run_id))
    return conn


def decide(conn, approval_id: str, person_id: str, approve: bool, reason: str | None = None) -> dict:
    row = conn.execute("SELECT run_id, job_id FROM approvals WHERE approval_id = %s", (approval_id,)).fetchone()
    if row is None:
        raise ServiceError(f"unknown approval {approval_id}")
    run_id, job_id = row["run_id"], row["job_id"]
    try:
        (approvals.approve if approve else approvals.reject)(conn, approval_id, person_id, _now(conn, run_id),
                                                             (reason or "")[:500] or None)
    except approvals.ApprovalError as e:
        raise ServiceError(str(e)) from None
    return job_view(_continue(conn, run_id, job_id), run_id, job_id)


def answer(conn, run_id: str, job_id: str, question_id: str, text: str) -> dict:
    """Record a person's answer (stored as data; it never changes risk levels) and continue the job."""
    _job(conn, run_id, job_id)
    if question_id not in store.rebuild_state(conn, run_id, job_id)["questions_open"]:
        raise ServiceError(f"no open question {question_id}")
    store.append(conn, run_id, job_id, "QuestionAnswered",
                 {"question_id": question_id, "answer": (text or "")[:2000]}, _now(conn, run_id))
    return job_view(_continue(conn, run_id, job_id), run_id, job_id)


def advance_clock(conn, run_id: str, until: str) -> list[dict]:
    run = _run(conn, run_id)
    if not _is_sim(run):
        raise ServiceError("only simulated runs have a clock to advance")
    sim = Simulator.resume(conn, run_id)
    try:
        sim.advance_to(until)
    except ValueError as e:
        raise ServiceError(str(e)) from None
    return [job_view(sim.conn, run_id, j) for j in sim.jobs()]
