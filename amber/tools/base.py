"""Tool framework: every tool declares its risk in code (docs/DESIGN.md §2; SECURITY.md §2.3, §2.4).

The planner (phase 5) sees `catalog()`; it can only call registered tools, with validated input.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

import psycopg
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict

from amber.project_data import ProjectData
from amber.schemas import Citation, Risk


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ToolUnavailable(Exception):
    """Injected or real outage; the caller may retry."""


class ToolInputError(ValueError):
    """Input was well-formed but not allowed (bad recipient, path outside the project, ...)."""


@dataclass
class ToolContext:
    conn: psycopg.Connection
    run_id: str
    job_id: str
    data: ProjectData
    sim_time: datetime
    approval_id: str | None = None
    preapproved_external: bool = False


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    risk: Risk
    input_model: type[ToolInput]
    run: Callable[[ToolContext, ToolInput], dict]
    key_for: Callable[[ToolContext, ToolInput], str] | None = None
    amount_field: str | None = None   # input field holding the money amount, for approval routing


_REGISTRY: dict[str, Tool] = {}
# shortcut: in-memory per process; the simulator re-applies failures after a restart. Persist if that changes.
_FAILURES: dict[tuple[str, str], int] = {}


def register(name: str, description: str, risk: Risk, input_model: type[ToolInput], key_for=None,
             amount_field: str | None = None):
    def deco(fn: Callable[[ToolContext, ToolInput], dict]):
        if name in _REGISTRY:
            raise ValueError(f"tool {name} registered twice")
        _REGISTRY[name] = Tool(name, description, risk, input_model, fn, key_for, amount_field)
        return fn
    return deco


def get(name: str) -> Tool:
    if name not in _REGISTRY:
        raise KeyError(f"unknown tool {name!r}")
    return _REGISTRY[name]


def catalog() -> list[dict]:
    return [{"name": t.name, "description": t.description, "risk": t.risk.value,
             "input_schema": t.input_model.model_json_schema()} for t in sorted(_REGISTRY.values(), key=lambda t: t.name)]


def set_failures(run_id: str, tool_name: str, times: int) -> None:
    get(tool_name)
    _FAILURES[(run_id, tool_name)] = times


def call(ctx: ToolContext, name: str, args: dict) -> dict:
    tool = get(name)
    inp = tool.input_model.model_validate(args)          # rejects unknown fields and bad types
    left = _FAILURES.get((ctx.run_id, name), 0)
    if left > 0:
        _FAILURES[(ctx.run_id, name)] = left - 1
        raise ToolUnavailable(f"{name} unavailable (injected failure, {left - 1} left)")
    ensure_seeded(ctx)
    out = tool.run(ctx, inp)
    out.setdefault("confidence", 1.0)  # direct read/write of the record; tools that guess (items.resolve) set their own
    return out


def cite(source_type: str, source_id: str, locator: str | None = None, quote: str | None = None) -> dict:
    return Citation(source_type=source_type, source_id=source_id, locator=locator,
                    quote=quote[:200] if quote else None).model_dump()


def ensure_seeded(ctx: ToolContext) -> None:
    """Copy the project's mailbox, submittal log and POs into run-scoped tables, once per run."""
    with ctx.conn.transaction():
        ctx.conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 1))", (ctx.run_id,))
        if ctx.conn.execute("SELECT 1 FROM run_seeded WHERE run_id = %s", (ctx.run_id,)).fetchone():
            return
        internal = {p.email.casefold() for p in ctx.data.people}
        for m in ctx.data.mailbox:
            ctx.conn.execute(
                "INSERT INTO mailbox_messages (run_id, email_id, thread_id, direction, from_addr, to_addrs, sent_at,"
                " subject, body) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (ctx.run_id, m.email_id, m.thread_id, "out" if m.from_addr.casefold() in internal else "in",
                 m.from_addr, Jsonb(m.to), m.sent_at, m.subject, m.body))
        for s in ctx.data.submittals:
            ctx.conn.execute("INSERT INTO submittal_state (run_id, submittal_id, row) VALUES (%s,%s,%s)",
                             (ctx.run_id, s.submittal_id, Jsonb(s.model_dump(mode="json"))))
        for po in ctx.data.purchase_orders:
            ctx.conn.execute("INSERT INTO po_state (run_id, po_number, row) VALUES (%s,%s,%s)",
                             (ctx.run_id, po.po_number, Jsonb(po.model_dump(mode="json"))))
        ctx.conn.execute("INSERT INTO run_seeded (run_id) VALUES (%s)", (ctx.run_id,))
