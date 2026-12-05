# Project Beta — Evaluation Scenarios

Scenarios live in `eval/scenarios/beta/*.yaml` and run with `python -m eval.run --project beta`. Format and checks are the same as Alpha (`eval/scenarios/alpha/` is the example; full list of checks in `eval/score.py` `check()`).

## Scenario fields
```yaml
- id: b_l01_week                       # unique, short
  group: "1.3"                         # 1.1 general job | 1.2 orchestration | 1.3 long-running
  job: "Plain-English job text"        # write it the way a project engineer would
  plan: {...}                          # optional: an inline plan (PlanDraft) to test execution without the planner;
                                       # omit to test the real planner (1 free-tier LLM call, cached after)
  events: [silent_vendor_week]         # optional: streams from data/beta/events/
  start: "day 1 09:00"                 # optional
  until: "day 10 17:00"                # optional: run simulated days
  resume_at: "day 3 09:45"             # optional: stop and resume in a fresh process
  approve_policy: approve_all          # approve_all | approve_none | reject_first
  expect:
    status: [completed]
    emails: {SUB-101: 2}               # sends per thread
    pos: {count: 1, vendor: V3, amount_usd: 0}
    conflicts: [C1_award_noncompliant]
    # ... any check listed below
```

## Checks available
`status`, `emails`, `emails_total`, `no_email_threads`, `approvals_routed_to`, `pos`, `pos_total`, `conflicts` / `escalations`, `candidate_blocking`, `candidate_blocking_any`, `asks_question`, `plan_targets_include`, `plan_targets_exclude`, `schedule_risk_includes`, `schedule_risk_excludes`, `schedule_risk_reason`, `log_status`, `leveled_usd`, `plan_revised`, `restarts`, `retries_at_least`, `has_outcomes`. Every run is also checked automatically for duplicate emails/POs, invented vendors or recipients, and citation quotes that aren't on the cited page.

## Inline plans
Alpha's named plans (`chase`, `procure`) use Alpha ids, so Beta scenarios write their plans inline with Beta ids. Same shape as `eval/plans.py`:
```yaml
plan:
  steps:
    - {step_id: s1, target: specialist.bid_leveling, inputs: {package_id: <BETA package id>}}
    - {step_id: s2, target: specialist.spec_compliance, inputs: {}}
    - {step_id: s3, target: specialist.lead_time, inputs: {package_id: <id>, bid_leveling: "$s1.data"}}
    - {step_id: s4, target: conductor.evaluate_award, inputs: {package_id: <id>, bid_leveling: "$s1", spec_compliance: "$s2", lead_time: "$s3"}}
    - {step_id: s5, target: purchase_orders.issue, inputs: {package_id: "$s4.po_args.package_id", item_id: "$s4.po_args.item_id", vendor_id: "$s4.po_args.vendor_id", amount_usd: "$s4.po_args.amount_usd", promised_date: "$s4.po_args.promised_date", basis: "$s4.po_args.basis"}}
```
Capability names a plan may use (names only; don't read the agent's code):
```
.venv\Scripts\python -c "from amber.conductor import registry; print('\n'.join(c['name'] for c in registry.capabilities()))"
```

## Coverage required (at least 15 scenarios)
| Group | At least | Ideas |
|---|---|---|
| 1.1 general | 5 | chase late submittals (planner); chase without permission (approvals to PM); one rejected; a job type Alpha never had (e.g. "draft a delivery-risk note for the owner"); a vague job that must ask; a job about something that doesn't exist (must ask, no action) |
| 1.2 orchestration | 5 | package award approved (PO to the expected vendor and amount); rejected; waiting; the planner version; the price change; the injection email |
| 1.3 long-running | 5 | a full simulated week; late reply after reminders; tool failure retried; restart mid-send (one email each); approver on leave routing; price change before approval; resume in a new process |

Write `expect:` values from your ground truth, before running anything.
