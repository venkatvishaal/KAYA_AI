# Project Beta — Issues

Problems found while building Beta, and every failure from the blind run. Newest first. Record failures as they are; fixes happen in the agent afterwards (by the agent team, re-tested on Alpha), not by changing Beta to suit the agent.

| Date | Phase | Issue | Impact | Status |
|---|---|---|---|---|
| 2026-12-05 | B9 | **Free-tier quota ran out during the run** (all keys and models rate-limited) | b_o01, b_o02, b_o03: spec_compliance step failed; b_o04: planner couldn't plan (agent asked a person, did nothing, which is the correct fallback) | Not an agent logic failure. Re-run these 4 when quota resets; the cache keeps the calls that succeeded |
| 2026-12-05 | B9 | b_g01: the planner answered "which could hold up the building" with `schedule.float_for` + a draft instead of the schedule-risk specialist | The scorer only reads the schedule-risk specialist's items, so the check fails even though the draft may name the fire pump | Agent team: either nudge the planner toward the specialist for risk questions, or let the scorer read float_for results |
| 2026-12-05 | B9 | b_g04 (job type never seen): planner passed the whole `items.resolve` result (`$s1`) where `schedule.float_for` needs an item id (`$s1.item.item_id`) | Step failed with a validation error; job stopped visibly (nothing wrong was done) | **Real agent weakness.** Agent team: validate reference types at plan time and use the repair call, or document result fields in tool descriptions |
| 2026-12-05 | B9 | b_l01 expected 1 restart, got 0: the restart event is at day 5 12:00, but the job had already completed (SUB-101 escalated day 5 09:30), and restarts are only logged for open jobs | Scenario expectation error by the Beta builder, not an agent failure | Fix the scenario (drop `restarts` or move the restart earlier) in the next Beta revision |
| 2026-12-05 | B9 | **Ground-truth error found:** spec 2.2.C requires bayonet fusing; only S10's product data mentions it. The answer key marks S11-S15 compliant on 2.2.C | The agent flagged S11 2.2.C (scored as an "extra" problem, precision 0.8) and left 1 item unknown; with a correct key, both would likely count as right or partly right | Builder mistake. Correct ground_truth/spec_compliance.json (2.2.C missing for S11-S15) in the next revision, then re-score |
| 2026-12-05 | B3 | Long-form dates ("4 January 2027", "January 6, 2027") in S11/S12 bids | Bid leveling reads only ISO dates, so validity end dates for those two bids are not computed (lower confidence) | Known agent limit, planted on purpose; not scored directly |

## Blind run summary (fill in after B9)
| Metric | Result |
|---|---|
| Task success | **14/21** (1.1: 5/7, 1.2: 2/6, 1.3: 7/8) |
| Duplicate actions | **0** |
| Invented entities | **0** |
| Citation validity | **127/127** |
| Bid leveling exclusions (precision / recall) | 1.0 / 1.0; leveled totals 6/6 exact; need-by verdicts 6/6 |
| Spec compliance problems (precision / recall) | 0.8 / 1.0 (the one "extra" traces to an answer-key error, see above); 1 unknown |
| Models | gemini-3.5-flash-lite only (3.8 and 3.5 quota already used up) |
| Result file | `eval/results/20261205-2342-beta.md` (commit 755b40e, no agent changes since the Alpha run) |

Of the 7 failures: 4 are the free-tier quota (would need a re-run), 1 is a scenario mistake and 1 is partly a scorer limit; 1 (b_g04) is a clear agent weakness.
