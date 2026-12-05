import threading
import time

import psycopg
import pytest

from amber import config, project_data
from amber.core import approvals, db, executor, log, store
from amber.core.executor import ActionBusy, ActionGaveUp, ApprovalRequired
from amber.schemas import Person, Risk
from tests.conftest import sim


class Crash(BaseException):
    """Simulates the process dying: not caught by `except Exception`."""


class FakeMailbox:
    def __init__(self):
        self.sent: list[dict] = []

    def send(self, payload: dict) -> dict:
        self.sent.append(payload)
        return {"message_id": f"m{len(self.sent)}"}

    def verify(self, payload: dict) -> dict | None:
        for i, m in enumerate(self.sent):
            if m == payload:
                return {"message_id": f"m{i + 1}"}
        return None


PAYLOAD = {"to": "submittals@ironbark-gen.example.com", "subject": "SUB-014 reminder 1"}
KEY_FIELDS = {"vendor": "V8", "submittal": "SUB-014", "reminder": 1}


def send(conn, run_id, fn, **kw):
    kw.setdefault("risk", Risk.external)
    kw.setdefault("preapproved_external", True)
    kw.setdefault("sim_time", sim(1))
    return executor.execute(conn, run_id, "J1", "mailbox.send", "V8", PAYLOAD, KEY_FIELDS, fn, **kw)


# ---------- idempotency ----------

def test_same_key_twice_runs_once(conn, run_id):
    mb = FakeMailbox()
    r1 = send(conn, run_id, mb.send)
    r2 = send(conn, run_id, mb.send)
    assert len(mb.sent) == 1 and r1 == r2


def test_key_normalisation():
    k = executor.idem_key
    assert k("J", "mailbox.send", "V8", {"to": "A@x.com "}) == k("J", "mailbox.send", " v8", {"to": "a@x.com"})
    assert k("J", "mailbox.send", "V8", {"reminder": 1}) != k("J", "mailbox.send", "V8", {"reminder": 2})


def test_crash_after_effect_recovers_without_repeating(conn, run_id):
    mb = FakeMailbox()

    def send_then_die(p):
        mb.send(p)
        raise Crash()

    with pytest.raises(Crash):
        send(conn, run_id, send_then_die)
    conn.close()  # "restart": new connection, nothing in memory
    conn2 = db.connect()
    out = executor.recover(conn2, run_id, {"mailbox.send": (mb.send, mb.verify)}, sim(1, 10))
    assert len(mb.sent) == 1 and list(out.values()) == [{"message_id": "m1"}]
    done = [e for e in store.events_for(conn2, run_id) if e.type == "ActionCompleted"]
    assert len(done) == 1 and done[0].payload["recovered"] is True
    conn2.close()


def test_crash_before_effect_reruns_once(conn, run_id):
    mb = FakeMailbox()

    def die(p):
        raise Crash()

    with pytest.raises(Crash):
        send(conn, run_id, die)
    executor.recover(conn, run_id, {"mailbox.send": (mb.send, mb.verify)}, sim(1, 10))
    executor.recover(conn, run_id, {"mailbox.send": (mb.send, mb.verify)}, sim(1, 11))
    assert len(mb.sent) == 1


def test_tool_fails_twice_then_succeeds(conn, run_id):
    mb, calls = FakeMailbox(), {"n": 0}

    def flaky(p):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise ConnectionError("smtp down")
        return mb.send(p)

    for _ in range(2):
        with pytest.raises(ConnectionError):
            send(conn, run_id, flaky)
    send(conn, run_id, flaky)
    send(conn, run_id, flaky)  # already done: no 4th call
    assert len(mb.sent) == 1 and calls["n"] == 3
    st = store.rebuild_state(conn, run_id, "J1")
    assert len(st["actions_completed"]) == 1 and not st["actions_failed"] and not st["actions_intended"]


def test_gives_up_after_max_attempts(conn, run_id):
    def always_fail(p):
        raise ConnectionError("down")

    for _ in range(config.ACTION_MAX_ATTEMPTS):
        with pytest.raises(ConnectionError):
            send(conn, run_id, always_fail)
    with pytest.raises(ActionGaveUp):
        send(conn, run_id, always_fail)


def test_two_processes_same_action_run_once(conn, run_id):
    mb = FakeMailbox()
    results, lock = [], threading.Lock()

    def slow_send(p):
        time.sleep(0.4)
        with lock:
            return mb.send(p)

    def worker():
        c = db.connect()
        try:
            while True:
                try:
                    results.append(send(c, run_id, slow_send))
                    return
                except ActionBusy:
                    time.sleep(0.05)
        finally:
            c.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(mb.sent) == 1 and len(results) == 2 and results[0] == results[1]


# ---------- approvals ----------

def _alpha():
    pd = project_data.load("alpha")
    return pd.people, pd.project.approval_limits_usd


def test_irreversible_needs_bound_approval(conn, run_id):
    people, limits = _alpha()
    issued = []

    def issue_po(p):
        issued.append(p)
        return {"po": "PO-2001"}

    args = (conn, run_id, "J1", "po.issue", "V1", {"amount": 1200000}, {"package": "SWGR-480"}, issue_po)
    with pytest.raises(ApprovalRequired):
        executor.execute(*args, risk=Risk.irreversible, sim_time=sim(2))

    key = executor.idem_key("J1", "po.issue", "V1", {"package": "SWGR-480"})
    other = approvals.request(conn, run_id, "J1", "some-other-key", "other", 100, people, limits, sim(2))
    approvals.approve(conn, other, "P1", sim(2))
    with pytest.raises(ApprovalRequired):  # approval for a different action can't be reused
        executor.execute(*args, risk=Risk.irreversible, sim_time=sim(2), approval_id=other)

    apr = approvals.request(conn, run_id, "J1", key, "Issue PO to V1", 1200000, people, limits, sim(2))
    assert approvals.list_pending(conn, run_id, "J1")[0]["routed_to"] == "P3"
    with pytest.raises(ApprovalRequired):  # still pending
        executor.execute(*args, risk=Risk.irreversible, sim_time=sim(2), approval_id=apr)
    approvals.approve(conn, apr, "P3", sim(2, 11), reason="leveled lowest compliant")
    assert executor.execute(*args, risk=Risk.irreversible, sim_time=sim(2), approval_id=apr) == {"po": "PO-2001"}
    assert len(issued) == 1


def test_external_needs_approval_unless_job_allows(conn, run_id):
    mb = FakeMailbox()
    with pytest.raises(ApprovalRequired):
        send(conn, run_id, mb.send, preapproved_external=False)
    send(conn, run_id, mb.send, preapproved_external=True)
    assert len(mb.sent) == 1


def test_approval_request_idempotent_and_decision_rules(conn, run_id):
    people, limits = _alpha()
    a1 = approvals.request(conn, run_id, "J1", "k1", "send reminder", None, people, limits, sim(1))
    a2 = approvals.request(conn, run_id, "J1", "k1", "send reminder", None, people, limits, sim(1))
    assert a1 == a2
    with pytest.raises(approvals.ApprovalError):
        approvals.approve(conn, a1, "P4", sim(1))  # not the routed approver
    approvals.reject(conn, a1, "P1", sim(1), reason="wrong vendor")
    with pytest.raises(approvals.ApprovalError):
        approvals.approve(conn, a1, "P1", sim(1))  # already decided


def test_routing_by_limit_and_leave():
    people, limits = _alpha()
    day1, day5 = sim(1).date(), sim(5).date()
    assert approvals.route(people, limits, None, day1)[1] == "P1"          # email: project manager
    assert approvals.route(people, limits, 30000, day1)[1] == "P1"
    assert approvals.route(people, limits, 1200000, day1)[1] == "P3"       # deputy limit 1.5M
    assert approvals.route(people, limits, 2000000, day1)[1] == "P2"       # director
    with pytest.raises(approvals.NoApproverAvailable):                    # director on leave, no delegate with authority
        approvals.route(people, limits, 2000000, day5)


def test_routing_follows_delegate_when_on_leave():
    people = [
        Person(person_id="D", name="Dir", role="director", email="d@x.example.com", delegate="E",
               leave=[{"start": "2026-12-11", "end": "2026-12-15"}]),
        Person(person_id="E", name="Dep", role="deputy", email="e@x.example.com", delegate="D"),
    ]
    # Delegate lacks authority: escalate instead of letting them approve.
    with pytest.raises(approvals.NoApproverAvailable):
        approvals.route(people, {"deputy": 100, "director": 1000}, 500, sim(5).date())
    # Delegate has authority: routed to them, with the reason recorded.
    role, who, reason = approvals.route(people, {"deputy": 2000, "director": 1000}, 500, sim(5).date())
    assert (role, who) == ("director", "E") and "D on leave" in reason
    # Not on leave: goes to the director.
    assert approvals.route(people, {"deputy": 2000, "director": 1000}, 500, sim(1).date())[1] == "D"


# ---------- event log ----------

def test_events_are_append_only(conn, run_id):
    store.append(conn, run_id, "J1", "JobSubmitted", {"goal": "chase submittals"}, sim(1))
    with pytest.raises(psycopg.Error):
        conn.execute("UPDATE events SET type = 'JobCompleted' WHERE run_id = %s", (run_id,))
    with pytest.raises(psycopg.Error):
        conn.execute("DELETE FROM events WHERE run_id = %s", (run_id,))


def test_bad_event_type_rejected(conn, run_id):
    with pytest.raises(Exception):
        store.append(conn, run_id, "J1", "DropTables", {}, sim(1))


def test_state_rebuilt_after_restart_matches(conn, run_id):
    mb = FakeMailbox()
    store.append(conn, run_id, "J1", "JobSubmitted", {"goal": "chase late submittals"}, sim(1))
    store.append(conn, run_id, "J1", "StepStarted", {"step_id": "s1"}, sim(1))
    send(conn, run_id, mb.send)
    store.append(conn, run_id, "J1", "StepCompleted", {"step_id": "s1"}, sim(1))
    store.append(conn, run_id, "J1", "TimerSet", {"timer_id": "t1", "due": "day 3 09:00"}, sim(1))
    before = store.rebuild_state(conn, run_id, "J1")
    conn2 = db.connect()
    after = store.rebuild_state(conn2, run_id, "J1")
    conn2.close()
    assert before == after
    assert after["status"] == "running" and after["steps"] == {"s1": "done"}
    assert len(after["actions_completed"]) == 1 and "t1" in after["timers_pending"]


def test_log_renders_readable_lines(conn, run_id):
    people, limits = _alpha()
    store.append(conn, run_id, "J1", "JobSubmitted", {"goal": "chase late submittals"}, sim(1, 8))
    send(conn, run_id, FakeMailbox().send)
    approvals.request(conn, run_id, "J1", "k-po", "Issue PO to V1", 1200000, people, limits, sim(2))
    lines = log.render(conn, run_id, "J1")
    assert lines[0].startswith("day 1 08:00") and "job submitted" in lines[0]
    assert any("done: mailbox.send -> V8" in l for l in lines)
    assert any("approval needed from P3" in l for l in lines)
