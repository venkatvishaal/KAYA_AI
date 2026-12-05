"""Append-only event store; job state is always rebuilt from events (docs/DESIGN.md §7, DECISIONS D5)."""
import secrets
from datetime import date, datetime

import psycopg
from psycopg.types.json import Jsonb

from amber.schemas import Event


def new_run(conn: psycopg.Connection, project: str, sim_start: date, note: str | None = None) -> str:
    run_id = f"run-{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
    conn.execute("INSERT INTO runs (run_id, project, sim_start, note) VALUES (%s, %s, %s, %s)",
                 (run_id, project, sim_start, note))
    return run_id


def get_run(conn: psycopg.Connection, run_id: str) -> dict:
    row = conn.execute("SELECT * FROM runs WHERE run_id = %s", (run_id,)).fetchone()
    if row is None:
        raise KeyError(f"unknown run {run_id}")
    return row


def append(conn: psycopg.Connection, run_id: str, job_id: str, type: str, payload: dict,
           sim_time: datetime) -> int:
    ev = Event(run_id=run_id, job_id=job_id, type=type, payload=payload, sim_time=sim_time)  # validates type
    row = conn.execute(
        "INSERT INTO events (run_id, job_id, type, payload, sim_time) VALUES (%s, %s, %s, %s, %s) RETURNING id",
        (ev.run_id, ev.job_id, ev.type, Jsonb(ev.payload), ev.sim_time)).fetchone()
    return row["id"]


def events_for(conn: psycopg.Connection, run_id: str, job_id: str | None = None) -> list[Event]:
    if job_id is None:
        rows = conn.execute("SELECT * FROM events WHERE run_id = %s ORDER BY id", (run_id,))
    else:
        rows = conn.execute("SELECT * FROM events WHERE run_id = %s AND job_id = %s ORDER BY id", (run_id, job_id))
    return [Event(**r) for r in rows]


def rebuild_state(conn: psycopg.Connection, run_id: str, job_id: str) -> dict:
    """Fold a job's events into its current state. Pure function of the event log."""
    s: dict = {
        "job_id": job_id, "status": "unknown", "goal": None, "plan": None, "plan_version": 0,
        "steps": {}, "results": {}, "actions_completed": [], "actions_intended": [], "actions_failed": [],
        "approvals_pending": {}, "approvals_decided": {}, "questions_open": {},
        "timers_pending": {}, "conflicts": [], "external_events": 0, "restarts": 0,
        "last_event_id": None, "last_sim_time": None,
    }
    for e in events_for(conn, run_id, job_id):
        p = e.payload
        match e.type:
            case "JobSubmitted":
                s["status"], s["goal"] = "running", p.get("goal")
            case "PlanCreated" | "PlanRevised":
                s["plan"], s["plan_version"] = p.get("plan") or s["plan"], s["plan_version"] + 1
                for sid in p.get("rerun", []):
                    s["steps"][sid] = "pending"
                    s["results"].pop(sid, None)
                if e.type == "PlanRevised" and p.get("rerun") and s["status"] == "completed":
                    s["status"] = "running"
            case "StepStarted":
                s["steps"][p["step_id"]] = "running"
            case "StepCompleted":
                s["steps"][p["step_id"]] = "skipped" if p.get("skipped") else "done"
                s["results"][p["step_id"]] = p.get("result")
            case "StepFailed":
                s["steps"][p["step_id"]] = "retrying" if p.get("retry") else "failed"
            case "ActionIntended":
                _add(s["actions_intended"], p["key"])
                _discard(s["actions_failed"], p["key"])
            case "ActionCompleted":
                _discard(s["actions_intended"], p["key"])
                _discard(s["actions_failed"], p["key"])
                _add(s["actions_completed"], p["key"])
            case "ActionFailed":
                _discard(s["actions_intended"], p["key"])
                _add(s["actions_failed"], p["key"])
            case "ApprovalRequested":
                s["approvals_pending"][p["approval_id"]] = p
            case "ApprovalGranted" | "ApprovalRejected":
                s["approvals_pending"].pop(p["approval_id"], None)
                s["approvals_decided"][p["approval_id"]] = "approved" if e.type == "ApprovalGranted" else "rejected"
            case "QuestionAsked":
                s["questions_open"][p["question_id"]] = p
            case "QuestionAnswered":
                s["questions_open"].pop(p["question_id"], None)
            case "TimerSet":
                s["timers_pending"][p["timer_id"]] = p
            case "TimerFired":
                s["timers_pending"].pop(p["timer_id"], None)
            case "ConflictDetected":
                s["conflicts"].append(p)
            case "ExternalEventReceived":
                s["external_events"] += 1
            case "AgentRestarted":
                s["restarts"] += 1
            case "JobCompleted":
                s["status"] = "completed"
        s["last_event_id"], s["last_sim_time"] = e.id, e.sim_time
    return s


def _add(lst: list, x) -> None:
    if x not in lst:
        lst.append(x)


def _discard(lst: list, x) -> None:
    if x in lst:
        lst.remove(x)
