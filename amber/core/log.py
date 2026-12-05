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
        case "PlanCreated" | "PlanRevised" if not p.get("rerun"):
            steps = p.get("plan", {}).get("steps", [])
            return ("plan revised: " if type_ == "PlanRevised" else "plan: ") + " -> ".join(s["target"] for s in steps)
        case "StepStarted":
            return f"step {p['step_id']} started ({p.get('target', '')})"
        case "StepCompleted":
            return f"step {p['step_id']} " + ("skipped: " + str(p.get('result', {}).get('skipped', '')) if p.get("skipped") else "done")
        case "StepFailed":
            return f"step {p['step_id']} failed: {p.get('error', '')}" + (" (will retry)" if p.get("retry") else "")
        case "SpecialistCalled":
            return f"handed to specialist {p['specialist']} via {p.get('via')}"
        case "SpecialistReturned":
            return (f"{p['specialist']} returned (confidence {p['confidence']:.2f}"
                    + (", needs a person" if p.get("needs_human") else "") + f", {p.get('latency_ms', 0)} ms)")
        case "ConflictDetected":
            return f"issue for a person [{p.get('rule_id')}]: {p.get('message', '')}"
        case "QuestionAsked":
            return f"question for a person: {p.get('text', '')}"
        case "JobCompleted":
            return "job completed"
        case "RetryScheduled":
            return f"could not do {p.get('what')}: {p.get('error')}; will retry"
        case "ExternalEventReceived":
            what = p.get("thread_id") or p.get("item_id") or p.get("vendor_id") or p.get("tool") or ""
            return f"event: {p.get('type')} {what} {('from ' + p['from_addr']) if p.get('from_addr') else ''}".strip()
        case "TimerSet":
            return f"timer set: {p.get('action')} on {p.get('thread_id')} due {p.get('due', '')[:16].replace('T', ' ')}"
        case "TimerFired":
            return f"timer {('cancelled (' + p.get('reason', '') + ')') if p.get('cancelled') else 'fired: ' + p.get('action', '')}" \
                   f" on {p.get('thread_id')}"
        case "PlanRevised" if p.get("rerun"):
            return f"re-plan ({p.get('reason')}): re-running {', '.join(p['rerun'])}"
        case _:
            detail = p.get("summary") or p.get("step_id") or p.get("message") or ""
            return f"{type_} {detail}".strip()


def render(conn: psycopg.Connection, run_id: str, job_id: str | None = None) -> list[str]:
    sim_start = store.get_run(conn, run_id)["sim_start"]
    return [f"{sim_label(sim_start, e.sim_time)}  [{e.job_id}]  {_describe(e.type, e.payload)}"
            for e in store.events_for(conn, run_id, job_id)]
