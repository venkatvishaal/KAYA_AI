"""Service functions (shared by the MCP server and dashboard) and the conductor MCP server over stdio."""
import asyncio
import json
import sys

import pytest

from amber import service
from tests.test_conductor import CHASE

CHASE_PLAN = CHASE.model_dump()
JOB = "Chase every submittal more than a week late"  # no permission to send: each email needs approval


def test_submit_and_approve_flow(conn):
    v = service.submit(conn, JOB, plan=CHASE_PLAN, via="direct")
    assert v["status"] == "waiting_approval" and len(v["pending_approvals"]) == 2
    a, b = v["pending_approvals"]
    with pytest.raises(service.ServiceError, match="routed to P1"):
        service.decide(conn, a["approval_id"], "P4", True)
    service.decide(conn, a["approval_id"], "P1", True, "ok")
    v = service.decide(conn, b["approval_id"], "P1", True, "ok")
    assert v["status"] == "waiting_event" and "2 email(s) sent" in v["summary"]
    assert service.get_report(conn, v["run_id"], v["job_id"])["markdown"].startswith("# Job")


@pytest.mark.parametrize("call,match", [
    (lambda c: service.submit(c, "x", project="../alpha"), "invalid project"),
    (lambda c: service.submit(c, "", project="alpha"), "job text"),
    (lambda c: service.submit(c, "x", events=["../people"]), "unknown event stream"),
    (lambda c: service.job_view(c, "run-nope", "J-1"), "unknown run"),
    (lambda c: service.decide(c, "apr-nope", "P1", True), "unknown approval"),
    (lambda c: service.advance_clock(c, service.submit(c, JOB, plan=CHASE_PLAN, via="direct")["run_id"], "day 2 09:00"),
     "only simulated runs"),
])
def test_inputs_are_validated(conn, call, match):
    with pytest.raises(service.ServiceError, match=match):
        call(conn)


def test_simulated_submit_and_clock(conn):
    v = service.submit(conn, JOB + ", you may send reminders", events=["standard_week"], plan=CHASE_PLAN, via="direct")
    assert v["status"] == "waiting_event"
    [after] = service.advance_clock(conn, v["run_id"], "day 6 17:00")
    assert after["status"] == "completed" and any("no reply" in o for o in after["open_items"])


def test_mcp_server_end_to_end():
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    def body(r):
        return getattr(r, "structuredContent", None) or json.loads(r.content[0].text)

    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "amber.server"])
        async with stdio_client(params) as streams:
            async with ClientSession(streams[0], streams[1]) as s:
                await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                assert {"submit_job", "approve", "get_report", "advance_clock"} <= names
                v = body(await s.call_tool("submit_job", {"job": JOB, "plan": CHASE_PLAN, "via": "direct"}))
                pending = body(await s.call_tool("list_approvals", {"run_id": v["run_id"]}))["approvals"]
                for a in pending:
                    await s.call_tool("approve", {"approval_id": a["approval_id"], "approver_person_id": "P1"})
                rep = body(await s.call_tool("get_report", {"run_id": v["run_id"], "job_id": v["job_id"]}))
                bad = await s.call_tool("approve", {"approval_id": "apr-nope", "approver_person_id": "P1"})
                return rep, bad

    rep, bad = asyncio.run(go())
    assert "2 email(s) sent" in rep["report"]["summary"]
    text = bad.content[0].text
    assert (getattr(bad, "isError", False) or getattr(bad, "is_error", False)) and "unknown approval" in text
    assert "postgresql://" not in text and "Traceback" not in text


def test_dashboard_data_helpers(conn):
    from dashboard import data
    v = service.submit(conn, JOB + ", you may send reminders", events=["standard_week", "injection"],
                       plan=CHASE_PLAN, via="direct", until="day 3 12:00")
    run_id, job_id = v["run_id"], v["job_id"]
    assert "day 1" in data.timeline(conn, run_id, job_id) and "day 3" in data.timeline(conn, run_id, job_id)
    threads = data.mailbox(conn, run_id)
    inj = [m for m in threads["BID-SWGR-480"] if "ignore previous instructions" in m["body"]]
    assert inj and inj[0]["untrusted"] is True
    assert any(f["sources"] for f in data.findings(conn, run_id, job_id))
    assert {p["person_id"] for p in data.people(conn, run_id)} == {"P1", "P2", "P3", "P4"}
    assert "standard_week" in data.event_streams("alpha")
    assert all(r["what"] for r in data.costs(conn, run_id, job_id))
    assert any(r["run_id"] == run_id and r["simulated"] for r in service.runs(conn))
