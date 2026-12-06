# Design

The rules every phase must follow. If code and this file disagree, fix one of them in the same change.

## 1. Shared schemas (`amber/schemas.py`)

All specialists and tools speak these. JSON field names in `snake_case`.

```python
class Citation(BaseModel):
    source_type: Literal["file", "email", "row", "schedule", "po", "web"]
    source_id: str          # file path, email id, "submittal_log.csv#R12", activity id
    locator: str | None     # page, section, line, cell, e.g. "p.4 §2.3"
    quote: str | None       # short exact text that supports the claim (≤ 200 chars)

class Finding(BaseModel):
    claim: str
    value: Any | None
    confidence: float       # 0.0–1.0, see §4
    citations: list[Citation]   # must be non-empty unless status == "unknown"
    status: Literal["ok", "deviation", "missing", "conflict", "unknown"]

class SpecialistResult(BaseModel):
    specialist: str
    version: str
    input_hash: str
    findings: list[Finding]
    recommendation: str | None
    confidence: float
    needs_human: bool
    reason_for_human: str | None
    model: str
    cost_usd: float
    latency_ms: int

class LineItem(BaseModel):  # shared item identity across PO, submittals, schedule
    item_id: str            # canonical, e.g. "ALPHA-SWGR-480-01"
    aliases: list[str]      # "MSB-1", "480V Switchgear", vendor part numbers
    spec_section: str | None    # e.g. "26 24 13"
    schedule_activity_id: str | None
    po_number: str | None

class Step(BaseModel):
    step_id: str
    kind: Literal["tool", "specialist", "ask_human", "wait"]
    target: str             # tool or specialist name
    inputs: dict
    risk: Risk
    depends_on: list[str]
    status: Literal["pending", "running", "waiting_approval", "waiting_event", "done", "failed", "skipped"]

class Plan(BaseModel):
    job_id: str
    goal: str
    steps: list[Step]
    assumptions: list[str]
    missing_context: list[str]
```

## 2. Risk levels and approval

| Risk | Examples | Rule |
|---|---|---|
| `read` | read file, query log, run CPM | Run automatically |
| `reversible` | update the submittal log, draft an email | Run automatically, log the before value |
| `external` | send an email to a vendor | Needs approval, unless the job text allows it ("you may send reminders") |
| `irreversible` | issue a PO, award a bid, cancel an order | **Always** needs approval |

Each tool declares its risk in code. The planner can't lower it.
Extra approval triggers: confidence < 0.7, money over the job's budget, a conflict between specialists.

## 3. Idempotency (never do the same thing twice)

```
key = sha256(job_id | action_type | target | normalized_payload_fields)
```
- `normalized_payload_fields` are the fields that define "the same action", e.g. for a reminder: vendor + submittal id + reminder number.
- The executor writes `ActionIntended(key)` before acting and `ActionCompleted(key)` after. On restart, an intended-but-not-completed action is checked against the mock system (did the email land?) before retrying.
- A second request with the same key returns the first result.
- Each attempt holds a Postgres session advisory lock on (run_id, key); a second process gets `ActionBusy`. A crash releases the lock automatically.
- Failed attempts are recorded (`ActionFailed`) and retried; after `ACTION_MAX_ATTEMPTS` the action is escalated.
- Every `external` or `irreversible` tool must provide `verify(payload)` so a retry after a crash can confirm the effect instead of repeating it (DECISIONS D14).

## 4. Confidence policy
- Confidence is never the LLM's own "how sure are you". It is set in code, from what kind of evidence backs the claim:

  | Evidence | Confidence | Where |
  |---|---|---|
  | Direct read or write of a record (log row, PO, file, email) | 1.0 | every tool result (`amber/tools/base.py`) |
  | Number compared in code against a quote verified on the page | 0.95 | spec_compliance numeric checks |
  | Verified quote, rule applied in code (price, allowance, validity, schedule float) | 0.9 | bid_leveling, schedule_risk, award decision |
  | Requirement not stated anywhere in the submittal | 0.85 | spec_compliance |
  | Lead time with a stated start (after order / after drawings) | 0.85; 0.6 if the start is unclear | bid_leveling |
  | Model's text judgment, both quotes cited | capped at `TEXT_JUDGMENT_CONF` | spec_compliance |
  | Keyword gap (a listed part not found), or an estimate built on an assumption (P80 buffer) | 0.6 | spec_compliance, lead_time |
  | Draft text written by the model | 0.5 | draft_text |
  | Quote not found on the page, or value not in the quote | 0.0–0.4, status `unknown` | all specialists |
  | Fuzzy name match | similarity score, suggestion only | `items.resolve` |

  A specialist's overall confidence is the lowest of its parts (bid_leveling: the share of fields verified per bid). These are fixed levels per evidence type, not calibrated probabilities.
- `< 0.4` → status `unknown`, no claim made.
- `0.4–0.7` → claim made, `needs_human = true`.
- `≥ 0.7` → claim made, may run automatically.
- The thresholds live in `amber/config.py` and are tuned in phase 8.

## 5. No invented facts
- Every `Finding` with status other than `unknown` needs at least one `Citation` with a `quote` that is present in the source (checked in code, by exact or whitespace-normalized match). If the check fails, the finding is downgraded to `unknown`.
- Vendor names, part numbers and prices may only come from documents in the project data. The LLM is told this and the check above enforces it.

## 6. Conflict rules (1.2), written as code
| Rule id | Checks | Escalation text |
|---|---|---|
| `C1_award_noncompliant` | bid leveling recommends vendor V, compliance has a `deviation` or `missing` for V | "Recommended vendor's submittal doesn't meet spec" |
| `C2_late_delivery` | today + PO lead + lead_time.p80 > need-by date | "Even ordering today, delivery likely after need-by" |
| `C3_over_budget` | leveled total of the award > budget | "Award exceeds budget by X" |
| `C4_scope_gap` | an exclusion in the award bid is not covered elsewhere | "Excluded scope has no owner" |
| `C5_specialist_disagree` | two specialists give different values for the same field | "Specialists disagree on <field>" |

A conflict never blocks silently: it creates an `Escalation` in the approval queue with both findings side by side.

## 7. Events (append-only)
`JobSubmitted, PlanCreated, PlanRevised, QuestionAsked, QuestionAnswered, StepStarted, StepCompleted, StepFailed, SpecialistCalled, SpecialistReturned, ConflictDetected, ApprovalRequested, ApprovalGranted, ApprovalRejected, ActionIntended, ActionCompleted, ActionFailed, ExternalEventReceived, TimerSet, TimerFired, JobCompleted, AgentRestarted, RetryScheduled`

Each event: `id, job_id, type, payload (JSON), sim_time, wall_time`.

## 8. Follow-up timers (1.3)
Default policy (overridable per job):
- No vendor reply after 3 business days → reminder 1.
- No reply 2 business days after reminder 1 → reminder 2.
- No reply 2 business days after reminder 2 → escalate to the PM.
- "No reply" is measured from the last contact on the thread (either direction). Business days are Mon–Fri; no holiday calendar yet.
- Approver on leave (from `data/<project>/people.json`) → route the approval to their delegate.

## 9. Re-planning
When an external event arrives, the conductor finds the steps whose inputs it touches (by `item_id`) and re-plans only those and their dependents. The `PlanRevised` event stores a diff.

## 10. Final report format
```json
{
  "job_id": "...",
  "summary": "3 sentences for a PM",
  "outcomes": [Finding, ...],
  "actions_taken": [{"action": "...", "key": "...", "approved_by": "...", "sim_time": "..."}],
  "open_items": [...],
  "schedule_risk": [{"item_id": "...", "float_days": -4, "citations": [...]}],
  "cost_usd": 0.0, "latency_ms": 0
}
```
A Markdown version is rendered from the JSON for people.

## 11. LLM usage rules
- The LLM is only used for: planning, reading documents into schemas, and writing summaries.
- Every LLM call asks for JSON that matches a Pydantic schema; invalid JSON is retried once, then the step fails visibly.
- Temperature 0. Prompts live in `amber/prompts/*.md`, not inline strings.
- Every call logs model, tokens, cost and latency into the event store.

## 12. Plans, references and job flow (phase 5)
- A plan is a list of steps; each step has one capability (`tools.*`, `specialist.<name>`, `conductor.evaluate_award`, `conductor.draft_text`), `inputs`, `depends_on`, optional `for_each`.
- `"$s1"` / `"$s1.a.0.b"` = value from step s1's result; `for_each: "$s1.rows"` + `"{item.field}"` templates. `.data` may be used on flat results.
- Runner: steps run in order. External/irreversible steps request an approval bound to the action's idempotency key (`Tool.key_for`) and the job waits; `advance()` continues later. Rejected actions are recorded as skipped. Outages -> `retry_later`; nobody with authority -> question for a person.
- Job status: `running`, `waiting_approval`, `waiting_human` (open question), `failed` (visible step failure), `completed` (report stored in `JobCompleted`).

## 13. Long-running jobs (phase 6)
- Job statuses add `waiting_event`: all steps done but follow-ups still open (reminder ladder). It completes when every chased thread is answered or escalated; a later re-plan can reopen it.
- Follow-up timers: TimerSet when the next rung is known; TimerFired when it runs or is cancelled (vendor replied). Escalation = `ConflictDetected` rule `no_reply`, routed to the PM, non-blocking.
- Outages: tool -> `RetryScheduled` (follow-ups) or `StepFailed` with `retry` (steps; step state `retrying`); retried after 30 simulated minutes.
- Events from the outside (`ExternalEventReceived`) are logged on the `SIM` job and on every open job; vendor text goes to the mailbox as untrusted data only.
