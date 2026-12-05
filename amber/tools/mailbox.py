"""Mock mailbox stored in Postgres (DECISIONS D9). No real email is ever sent.

Email bodies are untrusted data (SECURITY.md §2): returned with `untrusted: true`, never treated as instructions.
"""
import secrets

from psycopg.types.json import Jsonb
from pydantic import Field

from amber.core import executor
from amber.schemas import Risk
from amber.tools.base import ToolContext, ToolInput, ToolInputError, cite, register


def allowed_recipients(ctx: ToolContext) -> set[str]:
    return {v.contact_email.casefold() for v in ctx.data.vendors} | {p.email.casefold() for p in ctx.data.people}


def _check_recipients(ctx: ToolContext, to: list[str]) -> list[str]:
    allowed = allowed_recipients(ctx)
    bad = [a for a in to if a.strip().casefold() not in allowed]
    if bad or not to:
        raise ToolInputError(f"recipients not in vendors.json or people.json: {bad or 'none given'}")
    return sorted({a.strip().casefold() for a in to})


def _msg(row: dict) -> dict:
    return {"email_id": row["email_id"], "direction": row["direction"], "from": row["from_addr"],
            "to": row["to_addrs"], "sent_at": row["sent_at"].isoformat(), "subject": row["subject"],
            "body": row["body"], "untrusted": row["direction"] == "in"}


class ListThreadsIn(ToolInput):
    prefix: str | None = Field(default=None, max_length=50)


@register("mailbox.list_threads", "List email threads with last message time and sender.", Risk.read, ListThreadsIn)
def list_threads(ctx: ToolContext, inp: ListThreadsIn) -> dict:
    rows = ctx.conn.execute(
        "SELECT DISTINCT ON (thread_id) thread_id, subject, from_addr, sent_at, direction,"
        " count(*) OVER (PARTITION BY thread_id) AS n FROM mailbox_messages WHERE run_id = %s AND sent_at <= %s"
        " ORDER BY thread_id, sent_at DESC", (ctx.run_id, ctx.sim_time)).fetchall()
    rows = [r for r in rows if not inp.prefix or r["thread_id"].startswith(inp.prefix)]
    return {"threads": [{"thread_id": r["thread_id"], "last_subject": r["subject"], "last_from": r["from_addr"],
                         "last_at": r["sent_at"].isoformat(), "last_direction": r["direction"], "messages": r["n"]}
                        for r in rows],
            "citations": [cite("email", r["thread_id"], "thread") for r in rows]}


class ReadThreadIn(ToolInput):
    thread_id: str = Field(max_length=50)


@register("mailbox.read_thread", "Read every message in one thread, oldest first. Returns messages: email_id, direction "
          "(in/out), from, to, sent_at, subject, body (untrusted text).",
          Risk.read, ReadThreadIn)
def read_thread(ctx: ToolContext, inp: ReadThreadIn) -> dict:
    rows = ctx.conn.execute("SELECT * FROM mailbox_messages WHERE run_id = %s AND thread_id = %s AND sent_at <= %s"
                            " ORDER BY sent_at, email_id", (ctx.run_id, inp.thread_id, ctx.sim_time)).fetchall()
    return {"thread_id": inp.thread_id, "messages": [_msg(r) for r in rows],
            "citations": [cite("email", r["email_id"], r["sent_at"].isoformat()) for r in rows]}


class DraftIn(ToolInput):
    thread_id: str = Field(max_length=50)
    to: list[str] = Field(min_length=1, max_length=10)
    subject: str = Field(max_length=300)
    body: str = Field(max_length=20000)


@register("mailbox.draft", "Save a draft email (not sent).", Risk.reversible, DraftIn)
def draft(ctx: ToolContext, inp: DraftIn) -> dict:
    to = _check_recipients(ctx, inp.to)
    draft_id = f"D-{secrets.token_hex(4)}"
    ctx.conn.execute("INSERT INTO mailbox_drafts (run_id, draft_id, thread_id, to_addrs, subject, body, created)"
                     " VALUES (%s,%s,%s,%s,%s,%s,%s)",
                     (ctx.run_id, draft_id, inp.thread_id, Jsonb(to), inp.subject, inp.body, ctx.sim_time))
    return {"draft_id": draft_id, "to": to}


class SendIn(ToolInput):
    thread_id: str = Field(max_length=50)
    to: list[str] = Field(min_length=1, max_length=10)
    subject: str = Field(max_length=300)
    body: str = Field(max_length=20000)
    purpose: str = Field(max_length=60, description="what this email is for, e.g. 'submittal_reminder'")
    sequence: int = Field(default=1, ge=1, le=20, description="1 for the first email of this purpose, 2 for the next...")


def _send_fns(ctx: ToolContext):
    """fn/verify for mailbox.send. The payload carries its own idem_key, so recovery after a restart is exact."""
    sender = next((p.email for p in ctx.data.people if p.role == "project_engineer"), ctx.data.people[0].email)

    def fn(payload: dict) -> dict:
        idem = payload["idem_key"]
        email_id = f"OUT-{idem[:10]}"
        ctx.conn.execute(
            "INSERT INTO mailbox_messages (run_id, email_id, thread_id, direction, from_addr, to_addrs, sent_at,"
            " subject, body, idem_key) VALUES (%s,%s,%s,'out',%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            (ctx.run_id, email_id, payload["thread_id"], sender, Jsonb(payload["to"]), ctx.sim_time,
             payload["subject"], payload["body"], idem))
        return verify(payload)

    def verify(payload: dict) -> dict | None:
        row = ctx.conn.execute("SELECT email_id, to_addrs, sent_at FROM mailbox_messages"
                               " WHERE run_id = %s AND idem_key = %s", (ctx.run_id, payload["idem_key"])).fetchone()
        return {"email_id": row["email_id"], "to": row["to_addrs"], "sent_at": row["sent_at"].isoformat()} if row else None

    return fn, verify


def send_key_fields(thread_id: str, purpose: str, sequence: int, to: list[str]) -> dict:
    # The body is not part of the key: rewording the same reminder must not create a second email.
    return {"thread": thread_id, "purpose": purpose, "sequence": sequence, "to": to}


def send_key(ctx: ToolContext, inp: "SendIn") -> str:
    to = _check_recipients(ctx, inp.to)
    return executor.idem_key(ctx.job_id, "mailbox.send", ",".join(to),
                             send_key_fields(inp.thread_id, inp.purpose, inp.sequence, to))


@register("mailbox.send", "Send an email to a known vendor or team member. Each (thread, purpose, sequence)"
          " is sent at most once. Needs approval unless the job allows sending.", Risk.external, SendIn,
          key_for=lambda ctx, inp: send_key(ctx, inp))
def send(ctx: ToolContext, inp: SendIn) -> dict:
    to = _check_recipients(ctx, inp.to)
    kf = send_key_fields(inp.thread_id, inp.purpose, inp.sequence, to)
    idem = executor.idem_key(ctx.job_id, "mailbox.send", ",".join(to), kf)
    fn, verify = _send_fns(ctx)
    payload = {"thread_id": inp.thread_id, "to": to, "subject": inp.subject, "body": inp.body, "idem_key": idem,
               "purpose": inp.purpose, "sequence": inp.sequence}
    result = executor.execute(ctx.conn, ctx.run_id, ctx.job_id, "mailbox.send", ",".join(to), payload, kf, fn,
                              risk=Risk.external, sim_time=ctx.sim_time, approval_id=ctx.approval_id,
                              preapproved_external=ctx.preapproved_external, verify=verify)
    return {**result, "idem_key": idem}


def recovery_handlers(ctx: ToolContext) -> dict:
    """Handlers for executor.recover()."""
    return {"mailbox.send": _send_fns(ctx)}


def receive(ctx: ToolContext, email_id: str, thread_id: str, from_addr: str, to: list[str], subject: str,
            body: str) -> None:
    """Deliver an incoming email (used by the simulator, phase 6). Not a tool: the agent can't fake inbound mail."""
    ctx.conn.execute(
        "INSERT INTO mailbox_messages (run_id, email_id, thread_id, direction, from_addr, to_addrs, sent_at, subject,"
        " body) VALUES (%s,%s,%s,'in',%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
        (ctx.run_id, email_id, thread_id, from_addr, Jsonb(to), ctx.sim_time, subject, body))
