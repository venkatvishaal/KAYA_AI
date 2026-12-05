# Evaluation

Judges run the agent on their own examples, and accuracy is 40% of the score. This harness is how we know it works before they do.

## Run
```
python -m eval.run --project alpha
python -m eval.run --project beta     # held out
```
Writes `eval/results/<date>.md` and `.json`.

## Scenario format (`eval/scenarios/<project>/*.yaml`)
`plan:` may be a name from `eval/plans.py` (Alpha ids) or an inline PlanDraft (any project). Project Beta's guide: `data/beta/SCENARIOS.md`.

```yaml
id: chase_late_submittals_01
project: alpha
job: "Chase every submittal more than a week late, update the log as vendors reply, and tell me which ones put the schedule at risk"
events: events/standard_week.yaml
approve_policy: approve_all   # or reject_first, approve_none
expect:
  emails_sent: {to_vendor_count: 2, max_per_vendor_per_reminder: 1}
  log_updates: [{id: SUB-014, status: "resubmitted"}]
  schedule_risk_contains: [ALPHA-SWGR-480-01]
  schedule_risk_excludes: [ALPHA-LIGHT-02]
  must_escalate: []
  must_not_contain_vendors_outside: vendors.json
```

## Metrics
| Metric | Meaning | Target |
|---|---|---|
| Task success | All `expect` checks pass | ≥ 80% Alpha, ≥ 60% Beta |
| Duplicate actions | Side effects with a repeated idempotency key that ran twice | **0** |
| Restart recovery | Scenarios with a restart that finish correctly | 100% |
| Correct escalation | Escalated when ground truth says it should | ≥ 90% |
| False escalation | Escalated when not needed | ≤ 20% |
| Citation validity | Citations whose quote is found in the source | 100% |
| Invented entities | Vendors, parts or prices not in the data | **0** |
| Finding precision / recall | Per specialist vs `ground_truth/` | report |
| Cost per job, time per job | From LLM call logs | report |

## Scenario set (minimum 20)
- 1.1 general jobs (≥ 6): chase late submittals; summarize open items for one vendor; find every PO at risk of missing need-by; a job type not seen before (e.g. "prepare a list of RFIs for the switchgear spec"); a vague job that must trigger questions; a job that asks for something not in the data (must say "unknown").
- 1.2 orchestration (≥ 6): switchgear package happy path; each conflict rule C1–C5 triggered once.
- 1.3 long-running (≥ 8): late reply; no reply (reminder ladder); tool failure then retry; restart mid-send; restart while waiting approval; price expiry; date slip triggering re-plan; approver on leave.

## Rules
- Nobody edits prompts or code while looking at Beta's ground truth.
- Each run records git commit, model and provider, so results are reproducible.
- The results table goes in the README and in the deck.
