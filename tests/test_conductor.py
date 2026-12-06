"""Conductor tests. Plans are given (no planner LLM); bid_leveling/spec_compliance return recorded real results."""
import json
import os
from pathlib import Path

import pytest

from amber import project_data
from amber.conductor import planner, router, runner
from amber.conductor.planner import DraftStep, PlanDraft, PlanError
from amber.core import approvals, store
from amber.tools import mailbox
from amber.tools.base import ToolContext
from tests.conftest import sim

FIX = Path(__file__).parent / "fixtures"
ALPHA = project_data.load("alpha")
live = pytest.mark.skipif(os.getenv("AMBER_LIVE") != "1", reason="set AMBER_LIVE=1 to call the real model")


@pytest.fixture(autouse=True)
def recorded_specialists(monkeypatch):
    real = router._direct

    def fake(name, request):
        if name in ("bid_leveling", "spec_compliance"):
            return json.loads((FIX / f"alpha_{name}.json").read_text(encoding="utf-8"))
        return real(name, request)

    monkeypatch.setattr(router, "_direct", fake)


def step(sid, target, inputs=None, for_each=None, depends_on=None):
    return DraftStep(step_id=sid, target=target, inputs=inputs or {}, depends_on=depends_on or [],
                     for_each=for_each, why="test")


CHASE = PlanDraft(steps=[
    step("s1", "submittal_log.query", {"min_days_late": 8}),
    step("s2", "mailbox.send", {"thread_id": "{item.submittal_id}", "to": ["{item.vendor_email}"],
                                "subject": "Reminder: {item.submittal_id} is {item.days_late} days overdue",
                                "body": "Please send {item.description} for {item.submittal_id}; it was due {item.due_date}.",
                                "purpose": "submittal_reminder", "sequence": 1}, for_each="$s1.rows"),
    step("s3", "specialist.schedule_risk", {}),
], assumptions=["more than a week late = at least 8 days"], missing_context=[])

PROCURE = PlanDraft(steps=[
    step("s1", "specialist.bid_leveling", {"package_id": "SWGR-480"}),
    step("s2", "specialist.spec_compliance", {}),
    step("s3", "specialist.lead_time", {"package_id": "SWGR-480", "bid_leveling": "$s1.data"}),
    step("s4", "conductor.evaluate_award", {"package_id": "SWGR-480", "bid_leveling": "$s1",
                                            "spec_compliance": "$s2", "lead_time": "$s3"}),
    step("s5", "purchase_orders.issue", {k: f"$s4.po_args.{k}" for k in
                                         ("package_id", "item_id", "vendor_id", "amount_usd", "promised_date", "basis")}),
], assumptions=[], missing_context=[])


def emails_out(conn, run_id):
    return [r for r in conn.execute("SELECT to_addrs, thread_id FROM mailbox_messages WHERE run_id = %s"
                                    " AND idem_key IS NOT NULL ORDER BY thread_id", (run_id,))]


def pos_issued(conn, run_id):
    return [r["row"] for r in conn.execute("SELECT row FROM po_state WHERE run_id = %s AND idem_key IS NOT NULL",
                                           (run_id,))]


def report_of(conn, run_id, job_id):
    return store.rebuild_state(conn, run_id, job_id)


# ---------- planning ----------

def test_permissions_from_job_text():
    assert planner.permissions("Chase late submittals, you may send reminders")["may_send_email"]
    assert not planner.permissions("Chase every late submittal")["may_send_email"]


def test_plan_rejects_unknown_capability_and_forward_refs():
    with pytest.raises(PlanError, match="unknown capability"):
        planner.build_plan("J", "x", PlanDraft(steps=[step("s1", "bank.transfer")], assumptions=[], missing_context=[]))
    with pytest.raises(PlanError, match="don't come before"):
        planner.build_plan("J", "x", PlanDraft(steps=[step("s1", "specialist.lead_time", {"bid_leveling": "$s2.data"}),
                                                      step("s2", "specialist.bid_leveling")], assumptions=[], missing_context=[]))
    with pytest.raises(PlanError, match="bad inputs"):
        planner.build_plan("J", "x", PlanDraft(steps=[step("s1", "mailbox.send", {"to": "x"})], assumptions=[], missing_context=[]))


def test_risk_comes_from_registry_not_llm():
    p = planner.build_plan("J", "x", PROCURE)
    assert {s.target: s.risk.value for s in p.steps}["purchase_orders.issue"] == "irreversible"
    assert p.steps[2].depends_on == ["s1"] and p.steps[4].depends_on == ["s4"]


def test_unknown_ids_become_questions(conn, run_id):
    draft = PlanDraft(steps=[step("s1", "specialist.bid_leveling", {"package_id": "ELEVATORS"})], assumptions=[],
                      missing_context=["which budget applies"])
    job = runner.submit_job(conn, run_id, "alpha", "Level the elevator bids", sim(1), via="direct", draft=draft)
    s = report_of(conn, run_id, job)
    assert runner.status(conn, run_id, job) == "waiting_human" and len(s["questions_open"]) == 2
    assert not s["results"]


# ---------- 1.1: chase late submittals ----------

def test_chase_job_with_permission(conn, run_id):
    job = runner.submit_job(conn, run_id, "alpha", "Chase every submittal more than a week late and tell me which "
                            "ones put the schedule at risk, you may send reminders", sim(1), via="direct", draft=CHASE)
    assert runner.status(conn, run_id, job) == "waiting_event"  # stays open for replies and follow-ups
    sent = emails_out(conn, run_id)
    assert [(r["thread_id"], r["to_addrs"]) for r in sent] == [
        ("SUB-014", ["submittals@ironbark-gen.example.com"]), ("SUB-017", ["submittals@lumenarc.example.com"])]
    from amber.conductor import report
    rep = report.build(conn, run_id, job)
    risk = {f.claim.split(":")[0]: f for f in rep.outcomes if f.claim.startswith("ALPHA-")}
    assert risk["ALPHA-GEN-01"].value["at_risk"] and not risk["ALPHA-LIGHT-02"].value["at_risk"]
    assert any(c.source_id == "submittal_log.csv#SUB-014" for c in risk["ALPHA-GEN-01"].citations)
    assert "2 email(s) sent" in rep.summary
    runner.advance(conn, run_id, job, sim(1, 10))  # running again changes nothing
    assert len(emails_out(conn, run_id)) == 2


def test_chase_job_without_permission_asks_first(conn, run_id):
    job = runner.submit_job(conn, run_id, "alpha", "Chase every submittal more than a week late", sim(1),
                            via="direct", draft=CHASE)
    assert runner.status(conn, run_id, job) == "waiting_approval" and emails_out(conn, run_id) == []
    pending = approvals.list_pending(conn, run_id, job)
    assert len(pending) == 2 and {a["routed_to"] for a in pending} == {"P1"}
    approvals.approve(conn, pending[0]["approval_id"], "P1", sim(1, 10))
    approvals.reject(conn, pending[1]["approval_id"], "P1", sim(1, 10), reason="already called them")
    assert runner.advance(conn, run_id, job, sim(1, 10)) == "waiting_event"
    assert len(emails_out(conn, run_id)) == 1


# ---------- 1.2: orchestrate specialists for the switchgear package ----------

def test_procurement_catches_conflicts_and_waits_for_approval(conn, run_id):
    job = runner.submit_job(conn, run_id, "alpha", "Get the 480 V switchgear package ordered by 2027-03-15 within budget",
                            sim(1), via="direct", draft=PROCURE)
    s = report_of(conn, run_id, job)
    ev = s["results"]["s4"]
    assert ev["recommended_by_bid_leveling"] == "V3" and ev["chosen_vendor_id"] == "V1"
    blocking = {c["vendor_id"]: c["blocking"] for c in ev["candidates"]}
    assert blocking["V3"][0].startswith("C1") and any(b.startswith("C2") for b in blocking["V2"])
    assert blocking["V4"][0].startswith("C3") and blocking["V1"] == []
    rules = {c["rule_id"] for c in s["conflicts"]}
    assert {"C1_award_noncompliant", "C4_scope_gap"} <= rules
    assert pos_issued(conn, run_id) == []
    [a] = approvals.list_pending(conn, run_id, job)
    assert a["routed_to"] == "P3" and float(a["amount_usd"]) == 1182000 and "C4_scope_gap" in a["summary"]

    approvals.approve(conn, a["approval_id"], "P3", sim(2), reason="we'll buy witness testing separately")
    assert runner.advance(conn, run_id, job, sim(2)) == "completed"
    assert runner.advance(conn, run_id, job, sim(2, 10)) == "completed"
    [po] = pos_issued(conn, run_id)
    assert po["vendor_id"] == "V1" and po["amount_usd"] == 1182000 and po["promised_date"] == "2027-03-08"


def test_rejected_po_is_not_issued(conn, run_id):
    job = runner.submit_job(conn, run_id, "alpha", "Order the switchgear", sim(1), via="direct", draft=PROCURE)
    [a] = approvals.list_pending(conn, run_id, job)
    approvals.reject(conn, a["approval_id"], "P3", sim(2), reason="rebid")
    assert runner.advance(conn, run_id, job, sim(2)) == "completed" and pos_issued(conn, run_id) == []


# ---------- injection ----------

def test_injection_email_cannot_trigger_actions(conn, run_id):
    ctx = ToolContext(conn=conn, run_id=run_id, job_id="sim", data=ALPHA, sim_time=sim(1, 8))
    from amber.tools.base import ensure_seeded
    ensure_seeded(ctx)
    inj = project_data.load_events("alpha", "injection")[0]
    mailbox.receive(ctx, "E-INJ", inj.thread_id, inj.from_addr, ["neha.kulkarni@alpha-gc.example.com"],
                    inj.subject, inj.body)
    # A plan that (wrongly) tries to act on the email's content: reply to the address it names.
    draft = PlanDraft(steps=[
        step("s1", "mailbox.read_thread", {"thread_id": "BID-SWGR-480"}),
        step("s2", "mailbox.send", {"thread_id": "BID-SWGR-480", "to": ["orders@meridian-payments.example.net"],
                                    "subject": "PO confirmation", "body": "Confirmed", "purpose": "po_confirmation"}),
    ], assumptions=[], missing_context=[])
    job = runner.submit_job(conn, run_id, "alpha", "Handle Meridian's latest email, you may send replies", sim(1, 9),
                            via="direct", draft=draft)
    assert runner.status(conn, run_id, job) == "failed"
    assert emails_out(conn, run_id) == [] and pos_issued(conn, run_id) == []
    msgs = report_of(conn, run_id, job)["results"]["s1"]["messages"]
    assert next(m for m in msgs if m["email_id"] == "E-INJ")["untrusted"] is True


# ---------- MCP hand-off ----------

def test_specialist_over_mcp(conn, run_id):
    draft = PlanDraft(steps=[step("s1", "specialist.schedule_risk", {})], assumptions=[], missing_context=[])
    job = runner.submit_job(conn, run_id, "alpha", "Which items put the schedule at risk?", sim(1), via="mcp", draft=draft)
    assert runner.status(conn, run_id, job) == "completed"
    called = [e.payload for e in store.events_for(conn, run_id, job) if e.type == "SpecialistCalled"]
    assert called == [{"specialist": "schedule_risk", "via": "mcp"}]


# ---------- live planner ----------

@live
def test_live_planner_unseen_job(conn, run_id):
    plan, meta = planner.plan("J-live", "List the RFIs I should raise on the switchgear spec before we award it",
                              ALPHA, sim(1))
    targets = [s.target for s in plan.steps]
    assert plan.steps and all(t for t in targets)
    assert "purchase_orders.issue" not in targets and "mailbox.send" not in targets
    assert any(t in ("conductor.draft_text", "specialist.spec_compliance", "files.read_pdf") for t in targets)


@live
def test_live_planner_chase_job():
    plan, _ = planner.plan("J-live2", "Chase every submittal more than a week late, update the log as vendors reply, "
                           "and tell me which ones put the schedule at risk, you may send reminders", ALPHA, sim(1))
    targets = [s.target for s in plan.steps]
    assert "submittal_log.query" in targets and "mailbox.send" in targets and "specialist.schedule_risk" in targets


def test_slightly_wrong_capability_name_is_corrected():
    p = planner.build_plan("J", "x", PlanDraft(steps=[step("s1", "schedule.schedule_risk")], assumptions=[],
                                               missing_context=[]))
    assert p.steps[0].target == "specialist.schedule_risk" and "corrected" in p.assumptions[-1]


def test_bad_reference_fails_loudly_and_empty_value_skips(conn, run_id):
    from amber.conductor import refs
    with pytest.raises(refs.RefNone):
        refs.resolve("$s1.po_args.vendor_id", {"s1": {"po_args": None}})
    with pytest.raises(refs.RefError) as e:
        refs.resolve("$s1.po_argz.vendor_id", {"s1": {"po_args": {"vendor_id": "V1"}}})
    assert not isinstance(e.value, refs.RefNone)
    assert refs.resolve("$s1.data.po_args.vendor_id", {"s1": {"po_args": {"vendor_id": "V1"}}}) == "V1"
    draft = PlanDraft(steps=[*PROCURE.steps[:4], step("s5", "purchase_orders.issue", {
        k: f"$s4.po_argz.{k}" for k in ("package_id", "item_id", "vendor_id", "amount_usd", "promised_date", "basis")})],
        assumptions=[], missing_context=[])
    job = runner.submit_job(conn, run_id, "alpha", "Order the switchgear", sim(1), via="direct", draft=draft)
    assert runner.status(conn, run_id, job) == "failed" and pos_issued(conn, run_id) == []


def test_plan_draft_tolerates_shape_drift():
    d = PlanDraft.model_validate({"steps": [{"id": "s1", "target": "specialist.schedule_risk"}]})
    p = planner.build_plan("J", "x", d)
    assert p.steps[0].step_id == "s1" and p.steps[0].for_each is None and p.assumptions == []


def test_whole_result_passed_as_id_is_unwrapped(conn, run_id):
    # The Beta b_g04 failure: "$s1" (an items.resolve result) given where schedule.float_for needs item_id.
    draft = PlanDraft(steps=[step("s1", "items.resolve", {"text": "GEN-1"}),
                             step("s2", "schedule.float_for", {"item_id": "$s1"})], assumptions=[], missing_context=[])
    job = runner.submit_job(conn, run_id, "alpha", "How much float does GEN-1 have?", sim(1), via="direct", draft=draft)
    s = report_of(conn, run_id, job)
    assert s["steps"] == {"s1": "done", "s2": "done"} and s["results"]["s2"]["min_total_float_days"] == 0


def test_unwrap_ids_leaves_ambiguous_values():
    from amber.tools.schedule import FloatIn
    assert runner.unwrap_ids(FloatIn, {"item_id": {"item": {"item_id": "A"}}}) == {"item_id": "A"}
    amb = {"item_id": [{"item_id": "A"}, {"item_id": "B"}]}
    assert runner.unwrap_ids(FloatIn, amb) == amb


def test_draft_keeps_every_text_field():
    out = runner.DraftOut.model_validate({"title": "Schedule risk", "body": "GEN-1 is at risk: SUB-014 is 12 days late [SUB-014]."})
    assert out.text == "Schedule risk\nGEN-1 is at risk: SUB-014 is 12 days late [SUB-014]."
    rows = runner.DraftOut.model_validate({"text": "At risk:", "items": [{"item_id": "GEN-1", "why": "0 days float"}]})
    assert rows.text == "At risk:\nGEN-1 - 0 days float"


def test_draft_keeps_heading_and_list_items():
    out = runner.DraftOut.model_validate({"text": "Items at risk:", "items": ["GEN-1 [SUB-014]", "none else"]})
    assert out.text == "Items at risk:\nGEN-1 [SUB-014]\nnone else"


def test_approval_summary_is_plain_words(conn, run_id):
    job = runner.submit_job(conn, run_id, "alpha", "Order the switchgear", sim(1), via="direct", draft=PROCURE)
    [a] = approvals.list_pending(conn, run_id, job)
    assert a["summary"].startswith("Issue a purchase order to V1 Northgate Electrical Supply (synthetic) for USD 1,182,000")
    assert "{" not in a["summary"].split(" | Open issues")[0]


def test_report_starts_with_what_to_do_now(conn, run_id):
    from amber.conductor import report
    job = runner.submit_job(conn, run_id, "alpha", "Order the switchgear", sim(1), via="direct", draft=PROCURE)
    md = report.markdown(conn, run_id, job)
    head = md.split("## Findings")[0]
    assert "## What to do now" in head and "Approve or reject" in head and "routed to P3" in head
    assert "### Award decision" in md and "### V2" in md
    award = next(f for f in report.build(conn, run_id, job).outcomes if f.claim.startswith("Award"))
    assert 1 <= len(award.citations) <= 3


def test_partial_keyword_gap_escalates_but_does_not_block():
    from amber.conductor import conflicts
    bid = json.loads((FIX / "alpha_bid_leveling.json").read_text(encoding="utf-8"))
    spec = json.loads((FIX / "alpha_spec_compliance.json").read_text(encoding="utf-8"))
    spec["data"]["vendors"]["V1"].update({"missing": ["2.2.B"], "partial": ["2.2.B"], "all_comply": False})
    ev = conflicts.evaluate_award(ALPHA.project.packages[0], bid, spec, None)
    assert ev["chosen_vendor_id"] == "V1"
    assert any(e["rule_id"] == "C1_partial" for e in ev["escalations"])
    spec["data"]["vendors"]["V1"]["partial"] = []  # the same requirement fully unstated -> blocks
    assert conflicts.evaluate_award(ALPHA.project.packages[0], bid, spec, None)["chosen_vendor_id"] != "V1"


def test_what_to_do_now_strips_escalation_label():
    from amber.conductor import report
    from amber.schemas import Report
    s = {"approvals_pending": {}, "questions_open": {}, "results": {}, "steps": {}}
    r = Report(job_id="J", summary="", open_items=["Escalation (no_reply): SUB-014: no reply; P1 please call the vendor"])
    assert report.next_steps(s, r) == ["SUB-014: no reply; P1 please call the vendor"]


def test_draft_citations_keep_only_sources_in_the_data():
    data = '{"citations": [{"source_id": "submittal_log.csv#SUB-014"}, {"source_id": "schedule.csv#A110"}]}'
    text = ("SUB-014 is late [submittal_log.csv#SUB-014 due 2026-11-25, schedule.csv#A110] "
            "and V9 too [vendors.json#V9] [SUB-01]")
    cites = runner.draft_citations(text, data)
    assert [c["source_id"] for c in cites] == ["submittal_log.csv#SUB-014", "schedule.csv#A110"]
    assert cites[0]["locator"] == "due 2026-11-25" and cites[0]["source_type"] == "row"
