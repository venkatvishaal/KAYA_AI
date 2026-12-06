"""Shared data formats for every tool, specialist and the conductor (docs/DESIGN.md §1).

Strict base: unknown fields are rejected (SECURITY.md §4).
"""
from datetime import date, datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- evidence ----------

class Citation(Strict):
    source_type: Literal["file", "email", "row", "schedule", "po", "web"]
    source_id: str                    # file path, email id, "submittal_log.csv#SUB-014", activity id
    locator: str | None = None        # "p.2 2.1.C", line, cell
    quote: str | None = Field(default=None, max_length=200)


FindingStatus = Literal["ok", "deviation", "missing", "conflict", "unknown"]


class Finding(Strict):
    claim: str
    value: Any = None
    confidence: float = Field(ge=0, le=1)
    citations: list[Citation] = []
    status: FindingStatus

    @model_validator(mode="after")
    def _needs_citation(self):
        if self.status != "unknown" and not self.citations:
            raise ValueError("a finding other than 'unknown' needs at least one citation")
        return self


class SpecialistResult(Strict):
    specialist: str
    version: str
    input_hash: str
    findings: list[Finding]
    recommendation: str | None = None
    confidence: float = Field(ge=0, le=1)
    needs_human: bool
    reason_for_human: str | None = None
    model: str
    cost_usd: float = 0.0
    latency_ms: int = 0
    data: dict = {}          # machine-readable details for the next agent (e.g. leveled totals per vendor)


# ---------- project data ----------

class LineItem(Strict):
    item_id: str
    description: str
    aliases: list[str] = []
    spec_section: str | None = None
    schedule_activity_ids: list[str] = []
    delivery_activity: str | None = None   # schedule activity that ends with delivery to site
    award_activity: str | None = None      # schedule activity that ends with the PO being issued
    po_number: str | None = None
    package: str | None = None


class Allowance(Strict):
    scope: str
    amount_usd: float
    basis: str


class Package(Strict):
    package_id: str
    description: str
    item_ids: list[str]
    budget_usd: float
    need_by: date
    allowances: list[Allowance] = []


class Project(Strict):
    project_id: str
    name: str
    synthetic: bool                  # true for demo data; false for a real project's documents
    sim_start: date                   # sim "day 1"
    schedule_calendar: Literal["calendar_days"]
    currency: Literal["USD"]
    packages: list[Package]
    approval_limits_usd: dict[str, float]  # role -> max amount they may approve


class LeavePeriod(Strict):
    start: date
    end: date


class Person(Strict):
    person_id: str
    name: str
    role: str
    email: str
    delegate: str | None = None       # person_id
    leave: list[LeavePeriod] = []


class Vendor(Strict):
    vendor_id: str
    name: str
    trades: list[str]
    contact_email: str
    phone: str | None = None


class SubmittalRow(Strict):
    submittal_id: str
    item_id: str
    vendor_id: str
    description: str
    status: Literal["not_sent", "awaiting_vendor", "submitted", "under_review", "revise_resubmit", "approved"]
    sent_date: date | None
    due_date: date
    last_contact: date | None


class PurchaseOrderRow(Strict):
    po_number: str
    item_id: str
    vendor_id: str
    amount_usd: float
    issued: date
    promised_date: date


class Activity(Strict):
    activity_id: str
    name: str
    duration_days: int = Field(ge=0)
    predecessors: list[str] = []      # finish-to-start, e.g. "A100" or "A100+5" (lag days)
    item_id: str | None = None


class Email(Strict):
    email_id: str
    thread_id: str
    from_addr: str
    to: list[str]
    sent_at: datetime
    subject: str
    body: str


SimEventType = Literal["vendor_reply", "email_received", "tool_failure", "restart",
                       "date_slip", "price_change"]


class SimEvent(Strict):
    at: str = Field(pattern=r"^day \d+ \d{2}:\d{2}$")
    type: SimEventType
    item_id: str | None = None
    thread_id: str | None = None
    from_addr: str | None = None
    subject: str | None = None
    body: str | None = None
    tool: str | None = None
    times: int | None = None
    new_promised_date: date | None = None
    vendor_id: str | None = None
    new_amount_usd: float | None = None
    note: str | None = None


# ---------- agent runtime ----------

class Risk(str, Enum):
    read = "read"
    reversible = "reversible"
    external = "external"
    irreversible = "irreversible"


StepStatus = Literal["pending", "running", "waiting_approval", "waiting_event", "done", "failed", "skipped"]


class Step(Strict):
    step_id: str
    kind: Literal["tool", "specialist", "internal", "ask_human", "wait"]
    target: str
    inputs: dict = {}
    risk: Risk
    depends_on: list[str] = []
    for_each: str | None = None      # "$s1.rows": run once per item; inputs may use {item.field}
    why: str = ""
    status: StepStatus = "pending"


class Plan(Strict):
    job_id: str
    goal: str
    steps: list[Step]
    assumptions: list[str] = []
    missing_context: list[str] = []


EventType = Literal[
    "JobSubmitted", "PlanCreated", "PlanRevised", "QuestionAsked", "QuestionAnswered",
    "StepStarted", "StepCompleted", "StepFailed", "SpecialistCalled", "SpecialistReturned",
    "ConflictDetected", "ApprovalRequested", "ApprovalGranted", "ApprovalRejected",
    "ActionIntended", "ActionCompleted", "ActionFailed", "ExternalEventReceived", "TimerSet", "TimerFired",
    "JobCompleted", "AgentRestarted", "RetryScheduled",
]


class Event(Strict):
    id: int | None = None
    run_id: str
    job_id: str
    type: EventType
    payload: dict = {}
    sim_time: datetime
    wall_time: datetime | None = None


class Question(Strict):
    question_id: str
    job_id: str
    text: str
    why: str
    options: list[str] = []


class Escalation(Strict):
    escalation_id: str
    job_id: str
    rule_id: str                      # C1..C5 (DESIGN.md §6) or "low_confidence"
    message: str
    findings: list[Finding]


class ActionRecord(Strict):
    action: str
    key: str
    approved_by: str | None = None
    sim_time: datetime


class ScheduleRisk(Strict):
    item_id: str
    float_days: int
    citations: list[Citation]


class Report(Strict):
    job_id: str
    summary: str
    outcomes: list[Finding] = []
    actions_taken: list[ActionRecord] = []
    open_items: list[str] = []
    schedule_risk: list[ScheduleRisk] = []
    cost_usd: float = 0.0
    latency_ms: int = 0
