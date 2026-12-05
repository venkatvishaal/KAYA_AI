"""Standing orders after a reminder is sent (docs/DESIGN.md §8). Code, not LLM.

For every thread a job sent a `submittal_reminder` on:
- vendor contact after the last reminder -> the thread is answered; its pending timer is cancelled;
- else 2 business days after reminder 1 -> reminder 2; 2 business days after reminder 2 -> escalate to the PM.
Timers are recorded as TimerSet / TimerFired events with deterministic ids, so a restart never repeats them.
"""
from datetime import datetime

from amber.core import store
from amber.sim.clock import add_business_days
from amber.tools.base import ToolContext, ToolUnavailable

REMINDER = "submittal_reminder"
MAX_REMINDERS = 2
WAIT_BUSINESS_DAYS = 2


def reminder_threads(conn, run_id: str, job_id: str) -> dict[str, dict]:
    rows = conn.execute(
        "SELECT a.payload, m.sent_at FROM actions a JOIN mailbox_messages m"
        " ON m.run_id = a.run_id AND m.idem_key = a.idem_key"
        " WHERE a.run_id = %s AND a.job_id = %s AND a.action_type = 'mailbox.send' AND a.status = 'completed'",
        (run_id, job_id)).fetchall()
    threads: dict[str, dict] = {}
    for r in rows:
        p = r["payload"]
        if p.get("purpose") != REMINDER:
            continue
        t = threads.setdefault(p["thread_id"], {"to": p["to"], "sent": []})
        t["sent"].append((p.get("sequence", 1), r["sent_at"]))
    for th, t in threads.items():
        t["sent"].sort()
        t["last_seq"], t["last_sent"] = t["sent"][-1]
        row = conn.execute("SELECT max(sent_at) AS t FROM mailbox_messages WHERE run_id = %s AND thread_id = %s"
                           " AND direction = 'in'", (run_id, th)).fetchone()
        t["last_inbound"] = row["t"]
        t["answered"] = bool(row["t"] and row["t"] > t["last_sent"])
    return threads


def _escalated(events, thread: str) -> bool:
    return any(e.type == "ConflictDetected" and e.payload.get("thread_id") == thread
               and e.payload.get("rule_id") == "no_reply" for e in events)


def next_action(t: dict, escalated: bool) -> tuple[str, datetime] | None:
    """('reminder'|'escalate', due time) or None if the thread needs nothing more."""
    if t["answered"] or escalated:
        return None
    due = add_business_days(t["last_sent"], WAIT_BUSINESS_DAYS)
    return ("reminder" if t["last_seq"] < MAX_REMINDERS else "escalate"), due


def open_threads(conn, run_id: str, job_id: str) -> list[str]:
    events = store.events_for(conn, run_id, job_id)
    return [th for th, t in reminder_threads(conn, run_id, job_id).items() if next_action(t, _escalated(events, th))]


def next_due(conn, run_id: str, job_id: str) -> datetime | None:
    events = store.events_for(conn, run_id, job_id)
    dues = [na[1] for th, t in reminder_threads(conn, run_id, job_id).items()
            if (na := next_action(t, _escalated(events, th)))]
    return min(dues) if dues else None


def tick(ctx: ToolContext, send_step) -> bool:
    """Do whatever is due for this job. `send_step(ctx, args)` sends through the runner's approval logic
    (returns runner.WAIT while waiting for approval). Returns True if something must be retried later."""
    conn, run_id, job_id, now = ctx.conn, ctx.run_id, ctx.job_id, ctx.sim_time
    s = store.rebuild_state(conn, run_id, job_id)
    events = store.events_for(conn, run_id, job_id)
    fired = {e.payload["timer_id"] for e in events if e.type == "TimerFired"}
    retry = False
    for th, t in reminder_threads(conn, run_id, job_id).items():
        pending = {tid: p for tid, p in s["timers_pending"].items() if p.get("thread_id") == th}
        na = next_action(t, _escalated(events, th))
        if na is None:
            for tid in pending:
                store.append(conn, run_id, job_id, "TimerFired",
                             {"timer_id": tid, "thread_id": th, "cancelled": True,
                              "reason": "vendor replied" if t["answered"] else "no longer needed"}, now)
            continue
        kind, due = na
        timer_id = f"{job_id}:{th}:{kind}:{t['last_seq'] + 1 if kind == 'reminder' else 'pm'}"
        if timer_id not in s["timers_pending"] and timer_id not in fired:
            store.append(conn, run_id, job_id, "TimerSet",
                         {"timer_id": timer_id, "thread_id": th, "action": kind, "due": due.isoformat()}, now)
        if now < due:
            continue
        if kind == "reminder":
            seq = t["last_seq"] + 1
            args = {"thread_id": th, "to": t["to"], "purpose": REMINDER, "sequence": seq,
                    "subject": f"Reminder {seq}: {th} is overdue",
                    "body": f"Following up on {th}: we still haven't received it. Please send it or give us a firm "
                            f"date today. This is reminder {seq}."}
            try:
                out = send_step(ctx, args)
            except ToolUnavailable as e:
                store.append(conn, run_id, job_id, "RetryScheduled",
                             {"what": f"reminder {seq} on {th}", "error": str(e)}, now)
                retry = True
                continue
            if isinstance(out, dict):
                store.append(conn, run_id, job_id, "TimerFired", {"timer_id": timer_id, "thread_id": th,
                                                                    "action": f"sent reminder {seq}"}, now)
        else:
            pm = next((p.person_id for p in ctx.data.people if p.role == "project_manager"), None)
            store.append(conn, run_id, job_id, "ConflictDetected", {
                "rule_id": "no_reply", "thread_id": th, "routed_to": pm,
                "message": f"{th}: no reply after {t['last_seq']} reminders (last {t['last_sent']:%Y-%m-%d}); "
                           f"{pm} please call the vendor"}, now)
            store.append(conn, run_id, job_id, "TimerFired", {"timer_id": timer_id, "thread_id": th,
                                                                "action": f"escalated to {pm}"}, now)
    return retry


def record_reply(ctx: ToolContext, thread_id: str, kind: str, send_tool) -> None:
    """A vendor wrote on a thread this job chased: update the submittal log ("update the log as vendors reply")."""
    if thread_id not in reminder_threads(ctx.conn, ctx.run_id, ctx.job_id):
        return
    if not any(s.submittal_id == thread_id for s in ctx.data.submittals):
        return
    args = {"submittal_id": thread_id, "last_contact": ctx.sim_time.date().isoformat()}
    if kind == "vendor_reply":
        args["status"] = "submitted"
    send_tool(ctx, "submittal_log.update", args)
