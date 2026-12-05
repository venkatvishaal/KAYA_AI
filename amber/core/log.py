"""Human-readable action log rendered from events (what a project manager reads)."""
from datetime import date, datetime

import psycopg

from amber.core import store


def sim_label(sim_start: date, t: datetime) -> str:
    return f"day {(t.date() - sim_start).days + 1} {t:%H:%M}"


def _describe(type_: str, p: dict) -> str:
    match type_:
        case "JobSubmitted":
            return f"job submitted: {p.get('goal', '')}"
        case "ActionIntended":
            return f"about to {p['action']} -> {p['target']} (attempt {p.get('attempt', 1)})"
        case "ActionCompleted":
            return f"done: {p['action']} -> {p['target']}" + (" (confirmed after restart, not repeated)" if p.get("recovered") else "")
        case "ActionFailed":
            return f"failed: {p['action']} -> {p['target']}: {p.get('error', '')}"
        case "ApprovalRequested":
            return f"approval needed from {p['routed_to']} ({p['role']}): {p['summary']} [{p['reason']}]"
        case "ApprovalGranted":
            return f"approved by {p['by']}" + (f": {p['reason']}" if p.get("reason") else "")
        case "ApprovalRejected":
            return f"rejected by {p['by']}" + (f": {p['reason']}" if p.get("reason") else "")
        case "AgentRestarted":
            return "agent restarted; resuming from saved state"
        case _:
            detail = p.get("summary") or p.get("step_id") or p.get("message") or ""
            return f"{type_} {detail}".strip()


def render(conn: psycopg.Connection, run_id: str, job_id: str | None = None) -> list[str]:
    sim_start = store.get_run(conn, run_id)["sim_start"]
    return [f"{sim_label(sim_start, e.sim_time)}  [{e.job_id}]  {_describe(e.type, e.payload)}"
            for e in store.events_for(conn, run_id, job_id)]
