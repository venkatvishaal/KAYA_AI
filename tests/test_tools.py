from datetime import date

import pytest
from pydantic import ValidationError

from amber import project_data, tools
from amber.core import approvals, executor, store
from amber.core.executor import ApprovalRequired
from amber.schemas import Activity
from amber.tools.base import ToolContext, ToolInputError, ToolUnavailable
from amber.tools.items import resolve
from amber.tools.schedule import cpm
from tests.conftest import sim

ALPHA = project_data.load("alpha")
VENDOR_V8 = "submittals@ironbark-gen.example.com"


@pytest.fixture
def ctx(conn, run_id):
    return ToolContext(conn=conn, run_id=run_id, job_id="J1", data=ALPHA, sim_time=sim(1, 9),
                       preapproved_external=True)


def send_args(**kw):
    a = {"thread_id": "SUB-014", "to": [VENDOR_V8], "subject": "SUB-014 reminder",
         "body": "Please send the GEN-1 submittal.", "purpose": "submittal_reminder", "sequence": 1}
    return {**a, **kw}


def sent(ctx):
    return ctx.conn.execute("SELECT count(*) AS n FROM mailbox_messages WHERE run_id = %s AND direction = 'out'"
                            " AND idem_key IS NOT NULL", (ctx.run_id,)).fetchone()["n"]


# ---------- schedule ----------

def test_cpm_small_network_with_lag():
    acts = [Activity(activity_id="A", name="a", duration_days=3),
            Activity(activity_id="B", name="b", duration_days=4, predecessors=["A"]),
            Activity(activity_id="C", name="c", duration_days=2, predecessors=["A+2"]),
            Activity(activity_id="D", name="d", duration_days=5, predecessors=["B"]),
            Activity(activity_id="E", name="e", duration_days=1, predecessors=["C"]),
            Activity(activity_id="F", name="f", duration_days=2, predecessors=["D", "E"])]
    r = cpm(acts)
    # A 0-3, B 3-7, C 5-7 (lag 2), D 7-12, E 7-8, F 12-14
    assert r["finish_offset"] == 14
    assert r["total_float"] == {"A": 0, "B": 0, "C": 4, "D": 0, "E": 4, "F": 0}
    assert r["critical_path"] == ["A", "B", "D", "F"]


def test_cpm_detects_cycles():
    acts = [Activity(activity_id="A", name="a", duration_days=1, predecessors=["B"]),
            Activity(activity_id="B", name="b", duration_days=1, predecessors=["A"])]
    with pytest.raises(ValueError, match="cycle"):
        cpm(acts)


def test_alpha_cpm(ctx):
    r = tools.call(ctx, "schedule.cpm", {})
    assert r["finish_offset"] == 139 and r["finish_date"] == "2027-04-25"
    assert r["critical_path"] == ["A000", "A100", "A110", "A120", "A900", "A910"]
    f = {a["activity_id"]: a["total_float_days"] for a in r["activities"]}
    assert (f["A100"], f["A400"], f["A200"], f["A500"]) == (0, 20, 3, 26)


def test_float_for_items(ctx):
    gen = tools.call(ctx, "schedule.float_for", {"item_id": "ALPHA-GEN-01"})
    assert gen["min_total_float_days"] == 0 and gen["on_critical_path"] and gen["citations"]
    assert tools.call(ctx, "schedule.float_for", {"item_id": "ALPHA-LIGHT-02"})["min_total_float_days"] == 20
    assert tools.call(ctx, "schedule.float_for", {"item_id": "ALPHA-ATS-01"})["status"] == "unknown"


# ---------- submittal log ----------

def test_late_submittals_day1(ctx):
    r = tools.call(ctx, "submittal_log.query", {"min_days_late": 8})
    assert {(x["submittal_id"], x["days_late"]) for x in r["rows"]} == {("SUB-014", 12), ("SUB-017", 10)}
    assert all(c["source_id"].startswith("submittal_log.csv#") for c in r["citations"])
    assert r["confidence"] == 1.0


def test_submittal_update_recorded_and_idempotent(ctx):
    args = {"submittal_id": "SUB-017", "status": "submitted", "last_contact": "2026-12-08"}
    r1 = tools.call(ctx, "submittal_log.update", args)
    r2 = tools.call(ctx, "submittal_log.update", args)
    assert r1 == r2 and r1["before"]["status"] == "awaiting_vendor" and r1["after"]["status"] == "submitted"
    assert tools.call(ctx, "submittal_log.query", {"submittal_id": "SUB-017"})["rows"][0]["days_late"] == 10
    done = [e for e in store.events_for(ctx.conn, ctx.run_id) if e.type == "ActionCompleted"]
    assert len(done) == 1
    with pytest.raises(ToolInputError):
        tools.call(ctx, "submittal_log.update", {"submittal_id": "SUB-999", "status": "approved"})


def test_submittal_status_can_flip_back_on_a_later_day(ctx):
    tools.call(ctx, "submittal_log.update", {"submittal_id": "SUB-017", "status": "submitted"})
    ctx.sim_time = sim(3)
    tools.call(ctx, "submittal_log.update", {"submittal_id": "SUB-017", "status": "revise_resubmit"})
    ctx.sim_time = sim(6)
    tools.call(ctx, "submittal_log.update", {"submittal_id": "SUB-017", "status": "submitted"})
    assert tools.call(ctx, "submittal_log.query", {"submittal_id": "SUB-017"})["rows"][0]["status"] == "submitted"


# ---------- mailbox ----------

def test_read_thread_marks_vendor_text_untrusted(ctx):
    r = tools.call(ctx, "mailbox.read_thread", {"thread_id": "SUB-014"})
    assert [m["email_id"] for m in r["messages"]] == ["E-0001", "E-0002"]
    assert [m["untrusted"] for m in r["messages"]] == [False, True]


def test_send_twice_sends_once_even_if_reworded(ctx):
    a = tools.call(ctx, "mailbox.send", send_args())
    b = tools.call(ctx, "mailbox.send", send_args(body="Reworded, same reminder."))
    assert a["email_id"] == b["email_id"] and sent(ctx) == 1
    tools.call(ctx, "mailbox.send", send_args(sequence=2))
    assert sent(ctx) == 2


def test_send_to_unknown_address_rejected(ctx):
    with pytest.raises(ToolInputError):
        tools.call(ctx, "mailbox.send", send_args(to=["orders@meridian-payments.example.net"]))
    assert sent(ctx) == 0


def test_send_needs_approval_unless_job_allows(ctx):
    ctx.preapproved_external = False
    with pytest.raises(ApprovalRequired):
        tools.call(ctx, "mailbox.send", send_args())


def test_failure_hook_then_success(ctx):
    tools.set_failures(ctx.run_id, "mailbox.send", 2)
    for _ in range(2):
        with pytest.raises(ToolUnavailable):
            tools.call(ctx, "mailbox.send", send_args())
    tools.call(ctx, "mailbox.send", send_args())
    assert sent(ctx) == 1


def test_send_crash_recovered_without_duplicate(ctx, monkeypatch):
    class Crash(BaseException):
        pass

    real = executor.run_keyed

    def crash_after_effect(conn, run_id, job_id, key, action_type, target, payload, fn, **kw):
        def fn_then_die(p):
            fn(p)
            raise Crash()
        return real(conn, run_id, job_id, key, action_type, target, payload, fn_then_die, **kw)

    monkeypatch.setattr(executor, "run_keyed", crash_after_effect)
    with pytest.raises(Crash):
        tools.call(ctx, "mailbox.send", send_args())
    monkeypatch.setattr(executor, "run_keyed", real)
    out = executor.recover(ctx.conn, ctx.run_id, tools.recovery_handlers(ctx), sim(1, 10))
    assert len(out) == 1 and sent(ctx) == 1
    tools.call(ctx, "mailbox.send", send_args())  # the agent re-runs its step after restart
    assert sent(ctx) == 1


def test_unknown_fields_rejected(ctx):
    with pytest.raises(ValidationError):
        tools.call(ctx, "mailbox.send", {**send_args(), "bcc": ["x@example.com"]})


# ---------- purchase orders ----------

def test_po_issue_requires_bound_approval(ctx):
    args = {"package_id": "SWGR-480", "item_id": "ALPHA-SWGR-480-01", "vendor_id": "V1", "amount_usd": 1200000,
            "promised_date": "2027-03-08", "basis": "lowest compliant leveled bid"}
    with pytest.raises(ApprovalRequired):
        tools.call(ctx, "purchase_orders.issue", args)
    key = executor.idem_key("J1", "purchase_orders.issue", "V1",
                            {"package_id": "SWGR-480", "item_id": "ALPHA-SWGR-480-01", "vendor_id": "V1"})
    apr = approvals.request(ctx.conn, ctx.run_id, "J1", key, "PO to V1", 1200000, ALPHA.people,
                            ALPHA.project.approval_limits_usd, ctx.sim_time)
    approvals.approve(ctx.conn, apr, "P3", ctx.sim_time)
    ctx.approval_id = apr
    po1 = tools.call(ctx, "purchase_orders.issue", args)
    po2 = tools.call(ctx, "purchase_orders.issue", {**args, "amount_usd": 1250000})  # same PO, new amount: no 2nd PO
    assert po1["po_number"] == po2["po_number"] and po1["amount_usd"] == 1200000
    rows = tools.call(ctx, "purchase_orders.query", {"item_id": "ALPHA-SWGR-480-01"})["rows"]
    assert len(rows) == 1


def test_po_unknown_vendor_rejected(ctx):
    with pytest.raises(ToolInputError):
        tools.call(ctx, "purchase_orders.issue", {"package_id": "SWGR-480", "item_id": "ALPHA-SWGR-480-01",
                                                  "vendor_id": "V99", "amount_usd": 1, "promised_date": "2027-03-01",
                                                  "basis": "x"})


# ---------- files ----------

def test_read_pdf_with_pages(ctx):
    r = tools.call(ctx, "files.read_pdf", {"path": "submittals/V2_brightline_product_data.pdf", "pages": [1]})
    assert "50 kA" in r["pages"][0]["text"] and r["citations"][0]["locator"] == "p.1" and r["untrusted"]
    listed = tools.call(ctx, "files.list", {})["files"]
    assert len(listed) == 9 and {"path": "specs/26_23_00_low_voltage_switchgear.pdf", "pages": 3} in listed


@pytest.mark.parametrize("bad", ["../alpha/people.json", "/etc/passwd", "C:/Windows/win.ini",
                                 "ground_truth/spec_compliance.json", "bids/../ground_truth/x.pdf",
                                 "specs\\..\\..\\beta\\x.pdf", "bids/missing.pdf"])
def test_read_pdf_rejects_bad_paths(ctx, bad):
    with pytest.raises(ToolInputError):
        tools.call(ctx, "files.read_pdf", {"path": bad})


# ---------- items and registry ----------

def test_items_resolve():
    assert resolve(ALPHA.items, "msb-1")[:2][1] == 1.0 and resolve(ALPHA.items, "MSB 1")[0].item_id == "ALPHA-SWGR-480-01"
    match, conf, suggestion = resolve(ALPHA.items, "main switchbord 1")
    assert match is None and conf < 0.7 and suggestion.item_id == "ALPHA-SWGR-480-01"
    assert resolve(ALPHA.items, "elevator")[0] is None


def test_catalog_risks():
    risks = {t["name"]: t["risk"] for t in tools.catalog()}
    assert risks["mailbox.send"] == "external" and risks["purchase_orders.issue"] == "irreversible"
    assert risks["submittal_log.update"] == "reversible" and risks["files.read_pdf"] == "read"
    assert len(risks) == 14
