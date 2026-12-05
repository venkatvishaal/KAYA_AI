"""Simulated days: deliver scripted events, fire timers, inject failures and restarts, and keep jobs moving.

All state lives in Postgres events, so a Simulator can be dropped and rebuilt (`Simulator.resume`) at any time.
Event text from vendors is untrusted: it is stored in the mailbox and never parsed for instructions.
"""
import json
from datetime import datetime, time, timedelta

from amber import project_data, tools
from amber.conductor import followups, replan, router, runner
from amber.core import approvals, db, executor, store
from amber.sim.clock import from_label
from amber.tools import mailbox
from amber.tools.base import ToolContext, ensure_seeded

SIM_JOB = "SIM"
RETRY_AFTER = timedelta(minutes=30)


class Simulator:
    def __init__(self, conn, run_id: str, project: str, streams: list[str], via: str = "direct",
                 auto_approve: bool = False):
        self.conn, self.run_id, self.project, self.streams = conn, run_id, project, streams
        self.via, self.auto_approve = via, auto_approve
        self.data = project_data.load(project)
        self.start = self.data.project.sim_start
        queue = []
        for si, stream in enumerate(streams):
            for i, ev in enumerate(project_data.load_events(project, stream)):
                queue.append((from_label(ev.at, self.start), si, i, stream, ev))
        done = {(e.payload["stream"], e.payload["index"]) for e in store.events_for(conn, run_id, SIM_JOB)
                if e.type == "ExternalEventReceived"}
        self.queue = sorted(q for q in queue if (q[3], q[2]) not in done)
        last = store.events_for(conn, run_id)
        self.now = max((e.sim_time for e in last), default=datetime.combine(self.start, time(9, 0)))
        self.retry_at: datetime | None = None
        self.restarts = 0
        self._load_world()

    # ---------- construction ----------

    @classmethod
    def new(cls, conn, project: str, streams: list[str], via: str = "direct", auto_approve: bool = False) -> "Simulator":
        start = project_data.load(project).project.sim_start
        note = json.dumps({"sim": {"streams": streams, "via": via, "auto_approve": auto_approve}})
        run_id = store.new_run(conn, project, start, note=note)
        return cls(conn, run_id, project, streams, via, auto_approve)

    @classmethod
    def resume(cls, conn, run_id: str) -> "Simulator":
        run = store.get_run(conn, run_id)
        cfg = json.loads(run["note"] or "{}").get("sim")
        if not cfg:
            raise ValueError(f"run {run_id} was not started by the simulator")
        return cls(conn, run_id, run["project"], cfg["streams"], cfg["via"], cfg["auto_approve"])

    # ---------- simulated outside world (saved with the run so a new process continues identically) ----------

    def _cfg(self) -> dict:
        return json.loads(store.get_run(self.conn, self.run_id)["note"] or "{}")

    def _save_world(self) -> None:
        cfg = self._cfg()
        cfg.setdefault("sim", {})["world"] = {
            "now": self.now.isoformat(), "retry_at": self.retry_at.isoformat() if self.retry_at else None,
            "tool_failures": {name: n for (rid, name), n in tools.base._FAILURES.items() if rid == self.run_id and n},
            "specialist_failures": {k: v for k, v in router._FAILURES.items() if v}}
        self.conn.execute("UPDATE runs SET note = %s WHERE run_id = %s", (json.dumps(cfg), self.run_id))

    def _load_world(self) -> None:
        w = self._cfg().get("sim", {}).get("world")
        if not w:
            return
        self.now = max(self.now, datetime.fromisoformat(w["now"]))
        self.retry_at = datetime.fromisoformat(w["retry_at"]) if w["retry_at"] else None
        for name, n in w["tool_failures"].items():
            tools.set_failures(self.run_id, name, n)
        for name, n in w["specialist_failures"].items():
            router.set_failures(name, n)

    # ---------- helpers ----------

    def ctx(self, job_id: str) -> ToolContext:
        perms = {}
        if job_id != SIM_JOB:
            perms = runner._job_meta(self.conn, self.run_id, job_id)["permissions"]
        return ToolContext(conn=self.conn, run_id=self.run_id, job_id=job_id, data=self.data, sim_time=self.now,
                           preapproved_external=perms.get("may_send_email", False))

    def jobs(self) -> list[str]:
        return list(dict.fromkeys(e.job_id for e in store.events_for(self.conn, self.run_id)
                                  if e.type == "JobSubmitted"))

    def open_jobs(self) -> list[str]:
        return [j for j in self.jobs() if runner.status(self.conn, self.run_id, j) != "completed"]

    def _guard(self, fn):
        try:
            return fn()
        except executor.SimulatedCrash:
            self.restart("crash")
            return None

    # ---------- public API ----------

    def start_job(self, job_text: str, at: str | None = None, draft=None) -> str:
        if at:
            self.advance_to(at)
        before = set(self.jobs())
        self._guard(lambda: runner.submit_job(self.conn, self.run_id, self.project, job_text, self.now,
                                              via=self.via, draft=draft))
        job_id = next(j for j in self.jobs() if j not in before)
        # One attempt per tick: just set follow-up timers and schedule a retry if the first pass hit an outage.
        self._guard(lambda: followups.tick(self.ctx(job_id), lambda c, args: runner._tool(c, "mailbox.send", args)))
        s = store.rebuild_state(self.conn, self.run_id, job_id)
        if any(v == "retrying" for v in s["steps"].values()):
            self.retry_at = min(filter(None, [self.retry_at, self.now + RETRY_AFTER]))
        self._auto_approve(job_id)
        self._save_world()
        return job_id

    def advance_to(self, until: str | datetime) -> None:
        target = from_label(until, self.start) if isinstance(until, str) else until
        if self.retry_at is None and any((d := followups.next_due(self.conn, self.run_id, j)) and d <= self.now
                                         for j in self.open_jobs()):
            self.tick()  # catch up once on anything already due (a pending retry keeps its own time)
        for _ in range(2000):  # safety bound on ticks
            candidates = [self.queue[0][0]] if self.queue else []
            # Only future follow-up times: a due action that failed waits for retry_at instead of spinning.
            candidates += [d for j in self.open_jobs()
                           if (d := followups.next_due(self.conn, self.run_id, j)) and d > self.now]
            if self.retry_at:
                candidates.append(self.retry_at)
            due = [c for c in candidates if c <= target]
            if not due:
                break
            self.now = max(self.now, min(due))
            if self.retry_at and self.retry_at <= self.now:
                self.retry_at = None
            while self.queue and self.queue[0][0] <= self.now:
                self._deliver(self.queue.pop(0))
            self.tick()
        self.now = max(self.now, target)
        self._save_world()

    def tick(self) -> None:
        for job in self.open_jobs():
            self._guard(lambda j=job: self._tick_job(j))

    def restart(self, reason: str) -> None:
        """The agent process dies and comes back: new connection, nothing in memory, recover from the log."""
        self.restarts += 1
        try:
            self.conn.close()
        except Exception:  # the old connection may already be broken; we are replacing it anyway
            pass
        self.conn = db.connect()
        for job in self.open_jobs():
            store.append(self.conn, self.run_id, job, "AgentRestarted", {"reason": reason}, self.now)
        executor.recover(self.conn, self.run_id, tools.recovery_handlers(self.ctx(SIM_JOB)), self.now)
        self.tick()

    # ---------- internals ----------

    def _tick_job(self, job_id: str) -> None:
        ctx = self.ctx(job_id)
        retry = followups.tick(ctx, lambda c, args: runner._tool(c, "mailbox.send", args))
        st = runner.advance(self.conn, self.run_id, job_id, self.now)
        self._auto_approve(job_id)
        if retry or st == "retry_later":
            self.retry_at = min(filter(None, [self.retry_at, self.now + RETRY_AFTER]))

    def _auto_approve(self, job_id: str) -> None:
        if not self.auto_approve:
            return
        for _ in range(5):
            pending = approvals.list_pending(self.conn, self.run_id, job_id)
            if not pending:
                return
            for a in pending:
                approvals.approve(self.conn, a["approval_id"], a["routed_to"], self.now, reason="auto-approve (demo)")
            self._guard(lambda: runner.advance(self.conn, self.run_id, job_id, self.now))

    def _deliver(self, q) -> None:
        t, _, index, stream, ev = q
        email_id = f"SIM-{stream}-{index}"
        payload = {"stream": stream, "index": index, "email_id": email_id,
                   **ev.model_dump(mode="json", exclude_none=True, exclude={"at"})}
        store.append(self.conn, self.run_id, SIM_JOB, "ExternalEventReceived", payload, self.now)
        for job in self.open_jobs():
            store.append(self.conn, self.run_id, job, "ExternalEventReceived",
                         {k: v for k, v in payload.items() if k != "body"}, self.now)
        sysctx = self.ctx(SIM_JOB)
        ensure_seeded(sysctx)
        if ev.from_addr and ev.body:  # any vendor message lands in the mailbox as untrusted text
            pm = next((p.email for p in self.data.people if p.role == "project_manager"), self.data.people[0].email)
            mailbox.receive(sysctx, email_id, ev.thread_id or "INBOX", ev.from_addr, [pm],
                            ev.subject or ev.type.replace("_", " "), ev.body)
            if ev.thread_id:  # every job that chased this thread, even finished ones, keeps the log current
                for job in self.jobs():
                    self._guard(lambda j=job: followups.record_reply(
                        self.ctx(j), ev.thread_id, ev.type, lambda c, name, args: runner._tool(c, name, args)))
        match ev.type:
            case "tool_failure":
                if ev.tool.startswith("specialist."):
                    router.set_failures(ev.tool.removeprefix("specialist."), ev.times or 1)
                else:
                    tools.set_failures(self.run_id, ev.tool, ev.times or 1)
            case "restart":
                if ev.note and ev.note.startswith("after_first_action_intended:"):
                    executor.crash_after_next_intent(self.run_id, ev.note.split(":", 1)[1])
                else:
                    self.restart("scheduled restart")
            case "date_slip":
                po = next((r for r in tools.call(sysctx, "purchase_orders.query", {"item_id": ev.item_id})["rows"]), None)
                if po:
                    tools.call(sysctx, "purchase_orders.update_promised",
                               {"po_number": po["po_number"], "promised_date": ev.new_promised_date.isoformat(),
                                "source": email_id})
                for job in self.jobs():
                    replan.replan(self.conn, self.run_id, job, [ev.item_id] + ([po["po_number"]] if po else []),
                                  f"{ev.item_id} promised date moved to {ev.new_promised_date}", self.now)
            case "price_change":
                for job in self.jobs():
                    replan.replan(self.conn, self.run_id, job, [ev.vendor_id],
                                  f"{ev.vendor_id} revised its price to USD {ev.new_amount_usd:,.0f}", self.now)
