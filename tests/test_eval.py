"""The scorer must fail when the agent misbehaves, not only pass when it doesn't."""
from collections import Counter

from amber.schemas import Citation, Finding, Report
from eval import score
from eval.run import load_scenarios


def fake_facts(**over):
    f = {"status": "completed", "sends": [], "emails": Counter(), "pos": [], "approvals_routed_to": [],
         "conflicts": [], "asked": False, "plan_targets": [], "schedule_items": {}, "candidates": {}, "bids": {},
         "plan_revised": False, "restarts": 0, "retries": 0, "log": {}, "report": Report(job_id="J", summary=""),
         "models": []}
    return {**f, **over}


def send(thread, seq=1, to="submittals@ironbark-gen.example.com"):
    return {"thread_id": thread, "purpose": "submittal_reminder", "sequence": seq, "to": [to]}


def test_passing_and_failing_checks():
    f = fake_facts(emails=Counter({"SUB-014": 2, "SUB-017": 1}), conflicts=["no_reply"],
                   schedule_items={"ALPHA-GEN-01": {"at_risk": True, "reasons": ["x 11 days beyond float"]},
                                   "ALPHA-LIGHT-02": {"at_risk": False, "reasons": []}})
    good = score.check({"emails": {"SUB-014": 2, "SUB-017": 1}, "escalations": ["no_reply"],
                        "schedule_risk_includes": ["ALPHA-GEN-01"], "schedule_risk_excludes": ["ALPHA-LIGHT-02"],
                        "schedule_risk_reason": {"ALPHA-GEN-01": "11 days beyond float"}, "status": ["completed"]}, f)
    assert all(c["ok"] for c in good)
    bad = score.check({"emails": {"SUB-014": 1}, "escalations": ["C1_award_noncompliant"],
                       "schedule_risk_excludes": ["ALPHA-GEN-01"], "status": ["waiting_approval"],
                       "pos": {"count": 1, "vendor": "V1"}, "made_up_check": 1}, f)
    assert not any(c["ok"] for c in bad)


def test_duplicates_counted():
    f = fake_facts(sends=[send("SUB-014"), send("SUB-014"), send("SUB-014", 2)],
                   pos=[{"item_id": "I", "vendor_id": "V1"}, {"item_id": "I", "vendor_id": "V1"}])
    assert score.duplicates(f) == 2


def test_invented_entities_caught():
    rep = Report(job_id="J", summary="", outcomes=[Finding(claim="Award V9 the order", confidence=0.9, status="ok",
                                                           citations=[Citation(source_type="file", source_id="x")])])
    f = fake_facts(sends=[send("BID", to="orders@meridian-payments.example.net")],
                   pos=[{"item_id": "I", "vendor_id": "V77"}], report=rep)
    bad = score.invented("alpha", f)
    assert len(bad) == 3 and any("meridian-payments" in b for b in bad)


def test_citation_check_rejects_a_fake_quote():
    rep = Report(job_id="J", summary="", outcomes=[Finding(claim="c", confidence=0.9, status="deviation", citations=[
        Citation(source_type="file", source_id="submittals/V2_brightline_product_data.pdf", locator="p.1",
                 quote="Short-circuit current rating: 50 kA symmetrical at 480 V"),
        Citation(source_type="file", source_id="submittals/V2_brightline_product_data.pdf", locator="p.1",
                 quote="Short-circuit current rating: 100 kA"),
        Citation(source_type="file", source_id="submittals/V2_brightline_product_data.pdf", locator="p.2",
                 quote="Short-circuit current rating: 50 kA symmetrical at 480 V")])])
    assert score.citations("alpha", fake_facts(report=rep)) == (3, 1)


def test_scenarios_are_well_formed():
    scenarios = load_scenarios("alpha")
    assert len(scenarios) >= 20
    for s in scenarios:
        assert s["group"] in ("1.1", "1.2", "1.3") and s.get("expect"), s["id"]
        assert not [c for c in score.check(s["expect"], fake_facts()) if c["detail"] == "unknown check"], s["id"]


def test_scenario_plan_can_be_inline(conn):
    from eval.plans import PLANS
    from eval.run import run_scenario
    sc = {"id": "inline", "group": "1.1", "job": "Chase late submittals", "plan": PLANS["chase"],
          "approve_policy": "approve_none", "expect": {"emails_total": 0}}
    r = run_scenario(conn, "alpha", sc)
    assert r["passed"] and r["status"] == "waiting_approval"
