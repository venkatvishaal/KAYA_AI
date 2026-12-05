"""Amber Conductor as an MCP server (stdio): python -m amber.server

Every tool returns one JSON object (lists are wrapped) so clients get a single structured result.

Amber (or Claude Desktop, MCP Inspector...) gives it jobs in plain English, approves risky actions, and reads
reports. Errors come back as short messages: no tracebacks, no connection strings (SECURITY.md §8).
"""
from typing import Literal

import psycopg
from pydantic import ValidationError
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from amber import service
from amber.core import db

server = MCPServer("amber-conductor", instructions=(
    "Amber Conductor runs construction project jobs end to end: give it a job in plain English with submit_job. "
    "It asks a person before anything that can't be undone; use list_approvals / approve / reject. "
    "Every finding in get_report cites its source."))


def _call(fn, *args, **kwargs):
    try:
        with db.connect() as conn:
            db.migrate(conn)
            return fn(conn, *args, **kwargs)
    except service.ServiceError as e:
        raise ToolError(str(e)) from None
    except psycopg.Error:
        raise ToolError("database error; check that Postgres is running (python -m amber doctor)") from None
    except ValidationError as e:
        raise ToolError(f"invalid input: {e.errors()[0]['loc']} {e.errors()[0]['msg']}") from None
    except Exception as e:  # never leak internals to the client; details stay in the server's own stderr
        import sys
        print(f"amber-conductor error: {type(e).__name__}: {e}", file=sys.stderr)
        raise ToolError(f"internal error ({type(e).__name__})") from None


@server.tool(description="Start a job in plain English. Optional: simulate_events (e.g. ['standard_week']) runs it in "
                         "simulated days; until='day 10 17:00' moves the clock. plan is for demos/tests only.")
def submit_job(job: str, project: str = "alpha", simulate_events: list[str] | None = None,
               via: Literal["mcp", "direct"] = "mcp", until: str | None = None, plan: dict | None = None) -> dict:
    return _call(service.submit, job, project, simulate_events or None, via, plan, until)


@server.tool(description="Status, plan steps, pending approvals, open questions and open issues of a job.")
def job_status(run_id: str, job_id: str) -> dict:
    return _call(service.job_view, run_id, job_id)


@server.tool(description="Pending approvals in a run, with who they are routed to and why.")
def list_approvals(run_id: str) -> dict:
    return {"approvals": _call(service.list_approvals, run_id)}


@server.tool(description="Approve a pending action as the person it is routed to; the job continues.")
def approve(approval_id: str, approver_person_id: str, reason: str | None = None) -> dict:
    return _call(service.decide, approval_id, approver_person_id, True, reason)


@server.tool(description="Reject a pending action as the person it is routed to; the action is skipped.")
def reject(approval_id: str, approver_person_id: str, reason: str | None = None) -> dict:
    return _call(service.decide, approval_id, approver_person_id, False, reason)


@server.tool(description="Answer a question the agent asked; the job continues.")
def answer_question(run_id: str, job_id: str, question_id: str, answer: str) -> dict:
    return _call(service.answer, run_id, job_id, question_id, answer)


@server.tool(description="Move a simulated run's clock forward, e.g. until='day 6 17:00'.")
def advance_clock(run_id: str, until: str) -> dict:
    return {"jobs": _call(service.advance_clock, run_id, until)}


@server.tool(description="The job's report: findings with citations, actions taken, open items (JSON + markdown).")
def get_report(run_id: str, job_id: str) -> dict:
    return _call(service.get_report, run_id, job_id)


@server.tool(description="Readable action log of a run (or one job), one line per event.")
def get_log(run_id: str, job_id: str | None = None) -> dict:
    return {"lines": _call(service.get_log, run_id, job_id)}


@server.tool(description="Everything the agent can use: tools, specialists and internal steps, with risk levels.")
def list_capabilities() -> dict:
    return {"capabilities": service.capabilities()}


if __name__ == "__main__":
    server.run("stdio")
