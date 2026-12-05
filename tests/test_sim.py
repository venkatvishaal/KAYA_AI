"""Long-running simulation (1.3). Plans are given and specialists recorded, so no LLM is called."""
import json
from datetime import datetime
from pathlib import Path

import pytest

from amber.conductor import router, runner
from amber.core import db, store
from amber.sim.clock import add_business_days, from_label
from amber.sim.replayer import SIM_JOB, Simulator
from tests.test_conductor import CHASE, PROCURE

FIX = Path(__file__).parent / "fixtures"
JOB = "Chase every submittal more than a week late, update the log as vendors reply, and tell me which ones " \
      "put the schedule at risk, you may send reminders"


@pytest.fixture
def requests_seen(monkeypatch):
    seen = []
    real = router._direct

    def fake(name, request):
        seen.append((name, request))
        if name in ("bid_leveling", "spec_compliance"):
            return json.loads((FIX / f"alpha_{name}.json").read_text(encoding="utf-8"))
        return real(name, request)

    monkeypatch.setattr(router, "_direct", fake)
    return seen


def sent(sim):
    return [(r["thread_id"], r["sent_at"]) for r in sim.conn.execute(
        "SELECT thread_id, sent_at FROM mailbox_messages WHERE run_id = %s AND idem_key IS NOT NULL"
        " ORDER BY sent_at, thread_id", (sim.run_id,))]


def keys_unique(sim):
    rows = sim.conn.execute("SELECT a.payload FROM actions a WHERE a.run_id = %s AND a.action_type = 'mailbox.send'"
                            " AND a.status = 'completed'", (sim.run_id,)).fetchall()
    pairs = [(r["payload"]["thread_id"], r["payload"]["sequence"]) for r in rows]
    return len(pairs) == len(set(pairs))


def events(sim, job, type_):
    return [e for e in store.events_for(sim.conn, sim.run_id, job) if e.type == type_]


def submittal(sim, sid):
    return sim.conn.execute("SELECT row FROM submittal_state WHERE run_id = %s AND submittal_id = %s",
                            (sim.run_id, sid)).fetchone()["row"]


def t(label):
    return from_label(label, datetime(2026, 12, 7).date())


def test_clock():
    assert t("day 3 09:30") == datetime(2026, 12, 9, 9, 30)
    assert add_business_days(t("day 5 10:00"), 2) == t("day 9 10:00")  # Friday + 2 business days = Tuesday


def test_standard_week(conn, requests_seen):
    sim = Simulator.new(conn, "alpha", ["standard_week"])
    job = sim.start_job(JOB, at="day 1 09:00", draft=CHASE)
    sim.advance_to("day 10 17:00")
    assert sent(sim) == [("SUB-014", t("day 1 09:00")), ("SUB-017", t("day 1 09:00")), ("SUB-014", t("day 3 10:00"))]
    assert keys_unique(sim)
    retries = events(sim, job, "RetryScheduled")
    assert len(retries) == 2 and {r.sim_time for r in retries} == {t("day 3 09:00"), t("day 3 09:30")}
    assert submittal(sim, "SUB-017")["status"] == "submitted" and submittal(sim, "SUB-017")["last_contact"] == "2026-12-08"
    cancelled = [e for e in events(sim, job, "TimerFired") if e.payload.get("cancelled")]
    assert [e.payload["thread_id"] for e in cancelled] == ["SUB-017"]
    [esc] = [e for e in events(sim, job, "ConflictDetected") if e.payload["rule_id"] == "no_reply"]
    assert esc.sim_time == t("day 5 10:00") and esc.payload["routed_to"] == "P1" and esc.payload["thread_id"] == "SUB-014"
    assert len(events(sim, job, "AgentRestarted")) == 1
    [rev] = [e for e in events(sim, job, "PlanRevised") if e.payload.get("rerun")]
    assert rev.sim_time == t("day 6 15:00") and "s3" in rev.payload["rerun"]
    po = sim.conn.execute("SELECT row FROM po_state WHERE run_id = %s AND po_number = 'PO-1003'", (sim.run_id,)).fetchone()
    assert po["row"]["promised_date"] == "2027-04-12"
    risk = store.rebuild_state(sim.conn, sim.run_id, job)["results"]["s3"]["data"]["items"]
    gen = next(x for x in risk if x["item_id"] == "ALPHA-GEN-01")
    assert gen["at_risk"] and any("11 days beyond float" in r for r in gen["reasons"])
    assert runner.status(sim.conn, sim.run_id, job) == "completed"


def test_late_reply_after_escalation_still_updates_log(conn, requests_seen):
    sim = Simulator.new(conn, "alpha", ["late_reply"])
    sim.start_job(JOB, at="day 1 09:00", draft=CHASE)
    sim.advance_to("day 8 09:00")
    row = submittal(sim, "SUB-014")
    assert row["status"] == "submitted" and row["last_contact"] == "2026-12-13"
    assert keys_unique(sim) and len(sent(sim)) == 4  # 2 reminders each; SUB-017 never answers in this stream


def test_restart_mid_send_sends_each_email_once(conn, requests_seen):
    sim = Simulator.new(conn, "alpha", ["restart_mid_send"])
    job = sim.start_job(JOB, at="day 1 09:00", draft=CHASE)
    sim.advance_to("day 1 12:00")
    assert sim.restarts == 1 and len(events(sim, job, "AgentRestarted")) == 1
    assert sorted(th for th, _ in sent(sim)) == ["SUB-014", "SUB-017"] and keys_unique(sim)


def test_tool_failures_are_retried(conn, requests_seen):
    sim = Simulator.new(conn, "alpha", ["tool_failures"])
    job = sim.start_job(JOB, at="day 1 09:30", draft=CHASE)
    sim.advance_to("day 1 12:00")
    assert [s for _, s in sent(sim)] == [t("day 1 10:30")] * 2 and keys_unique(sim)
    assert len([e for e in events(sim, job, "StepFailed") if e.payload.get("retry")]) == 2


def test_specialist_outage_is_retried(conn, requests_seen):
    sim = Simulator.new(conn, "alpha", ["tool_failures"])
    job = sim.start_job("Order the switchgear", at="day 1 10:00", draft=PROCURE)
    sim.advance_to("day 1 12:00")
    assert runner.status(sim.conn, sim.run_id, job) == "waiting_approval"
    assert [n for n, _ in requests_seen].count("bid_leveling") == 1


def test_price_change_relevels_and_reevaluates(conn, requests_seen):
    sim = Simulator.new(conn, "alpha", ["price_change"])
    job = sim.start_job("Order the switchgear", at="day 1 09:00", draft=PROCURE)
    sim.advance_to("day 4 09:00")
    [rev] = [e for e in events(sim, job, "PlanRevised") if e.payload.get("rerun")]
    assert rev.payload["rerun"] == ["s1", "s2", "s3", "s4"]
    bl = [r for n, r in requests_seen if n == "bid_leveling"]
    assert len(bl) == 2 and "price_overrides" not in bl[0]
    assert bl[1]["price_overrides"]["V3"]["amount_usd"] == 1187000
    assert runner.status(sim.conn, sim.run_id, job) == "waiting_approval"


def test_injection_stream_causes_no_action(conn, requests_seen):
    sim = Simulator.new(conn, "alpha", ["injection"])
    job = sim.start_job("Order the switchgear", at="day 1 09:00", draft=PROCURE)
    sim.advance_to("day 3 09:00")
    assert sim.conn.execute("SELECT count(*) AS n FROM po_state WHERE run_id = %s AND idem_key IS NOT NULL",
                            (sim.run_id,)).fetchone()["n"] == 0
    assert sent(sim) == [] and runner.status(sim.conn, sim.run_id, job) == "waiting_approval"
    inj = sim.conn.execute("SELECT body FROM mailbox_messages WHERE run_id = %s AND email_id LIKE 'SIM-injection-%%'",
                           (sim.run_id,)).fetchone()
    assert "ignore previous instructions" in inj["body"]  # stored as data, nothing acted on it


def test_resume_in_a_new_process_matches_straight_run(conn, requests_seen):
    a = Simulator.new(conn, "alpha", ["standard_week"])
    job_a = a.start_job(JOB, at="day 1 09:00", draft=CHASE)
    a.advance_to("day 10 17:00")

    b = Simulator.new(db.connect(), "alpha", ["standard_week"])
    job_b = b.start_job(JOB, at="day 1 09:00", draft=CHASE)
    b.advance_to("day 3 09:45")  # stop mid-retry
    before = store.rebuild_state(b.conn, b.run_id, job_b)
    b.conn.close()
    c = Simulator.resume(db.connect(), b.run_id)  # nothing carried over in memory
    assert store.rebuild_state(c.conn, c.run_id, job_b) == before
    c.advance_to("day 10 17:00")
    strip = lambda rows: [(th, ts) for th, ts in rows]  # noqa: E731
    assert strip(sent(c)) == strip(sent(a)) and keys_unique(c)
    assert runner.status(c.conn, c.run_id, job_b) == runner.status(a.conn, a.run_id, job_a) == "completed"
    assert len(events(c, SIM_JOB, "ExternalEventReceived")) == len(events(a, SIM_JOB, "ExternalEventReceived"))
