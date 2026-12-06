# Project Beta — Issues

Problems found while building Beta, and every failure from the blind run. Newest first. Record failures as they are; fixes happen in the agent afterwards (by the agent team, re-tested on Alpha), not by changing Beta to suit the agent.

| Date | Phase | Issue | Impact | Status |
|---|---|---|---|---|
| 2026-12-06 | fix | Agent fix for the multi-part weakness (per-part check in code). Answer key r3 applied the written strictness rule to every requirement before the new code ran (adds 2.2.A 'UL classified' missing for S11-S15) | Beta spec compliance precision 1.0 / recall 1.0 (1 unknown). The same change breaks Alpha for now (see docs/ISSUES.md) | **Resolved:** final runs Alpha 22/22, Beta 21/21, spec compliance 1.0/1.0 on both |
| 2026-12-06 | re-run | **New agent weakness:** for multi-part text requirements (2.2.C 'tamper-resistant, dead-front, loop-feed ... with bayonet fusing'), the model judges a submittal that states only some parts as compliant | Spec compliance vs corrected key: precision 0.8, recall 0.444 (caught S11 as a deviation, called S12-S15 ok) | **Open.** Fix: extract each requirement's parts and mark unstated parts as missing in code. Needs a decision on strictness (e.g. is an unstated 'UL classified' in 2.2.A also missing? The answer key currently says no) and ~12 fresh LLM calls |
| 2026-12-05 | B9 | **Free-tier quota ran out during the run** (all keys and models rate-limited) | b_o01, b_o02, b_o03: spec_compliance step failed; b_o04: planner couldn't plan (agent asked a person, did nothing, which is the correct fallback) | **Resolved:** all 4 pass in the re-run (2026-12-06 00:03) |
| 2026-12-05 | B9 | b_g01: the planner answered "which could hold up the building" with `schedule.float_for` + a draft instead of the schedule-risk specialist | The scorer only reads the schedule-risk specialist's items, so the check fails even though the draft may name the fire pump | **Fixed (agent):** schedule-risk specialist description now covers 'what could delay / hold up' questions; passes in the re-run |
| 2026-12-05 | B9 | b_g04 (job type never seen): planner passed the whole `items.resolve` result (`$s1`) where `schedule.float_for` needs an item id (`$s1.item.item_id`) | Step failed with a validation error; job stopped visibly (nothing wrong was done) | **Fixed (agent):** runner unwraps a whole result to the one matching id field (`unwrap_ids`, tests added); items.resolve documents its output; planner prompt asks for exact fields. Passes in the re-run |
| 2026-12-05 | B9 | b_l01 expected 1 restart, got 0: the restart event is at day 5 12:00, but the job had already completed (SUB-101 escalated day 5 09:30), and restarts are only logged for open jobs | Scenario expectation error by the Beta builder, not an agent failure | **Fixed (data r2):** busy_week restart moved to day 4 12:00 while the job is open; passes |
| 2026-12-05 | B9 | **Ground-truth error found:** spec 2.2.C requires bayonet fusing; only S10's product data mentions it. The answer key marks S11-S15 compliant on 2.2.C | The agent flagged S11 2.2.C (scored as an "extra" problem, precision 0.8) and left 1 item unknown; with a correct key, both would likely count as right or partly right | **Fixed (answer key r2):** 2.2.C marked missing for S11-S15; expected award after requote stays S10. Re-scoring exposed the agent weakness below |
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

## Re-run after fixes (2026-12-06 00:03, `eval/results/20261206-0003-beta.md`)
Fixes: busy_week restart timing and 2.2.C answer key (Beta r2); agent: id unwrapping, planner hints (DECISIONS D22). Alpha re-checked: 16/16 non-planner scenarios, 0 duplicates.

| Metric | First run | Re-run |
|---|---|---|
| Task success | 14/21 | **21/21** |
| Duplicate actions / invented entities | 0 / 0 | 0 / 0 |
| Citation validity | 127/127 | 250/250 |
| Bid leveling (exclusions P/R, totals) | 1.0/1.0, 6/6 | 1.0/1.0, 6/6 |
| Spec compliance (P/R) | 0.8 / 1.0 (old key) | 0.8 / **0.444** (corrected key: exposes the multi-part requirement weakness) |
| Models | gemini-3.5-flash-lite | gemini-3.5-flash-lite |

Caveat: the re-run happened after the builder (also the agent author) saw the first results; only true data mistakes were corrected, and both fixes are documented above.

## Final run (2026-12-06 10:17, `eval/results/20261206-1017-beta.md`)
After the per-part spec check (DECISIONS D23) and answer key r3: **21/21**, 0 duplicates, 0 invented entities, citations 314/314, bid leveling exclusions 1.0/1.0 and 6/6 exact totals, spec compliance precision 1.0 / recall 1.0 (1 unknown). Alpha with the same code: 22/22, spec compliance 1.0/1.0 (answer key r2).
Honest note: these numbers come after the builder (also the agent author) saw earlier runs; every data and answer-key change is listed above with its reason, and the first run (14/21) stays on record.

## Clean run after removing test-data examples from prompts (2026-12-06 11:19, `eval/results/20261206-1119-beta.md`)
Our own audit found that the spec-extraction prompt had used this project's 2.2.C wording as its example, which inflated the 1.0/1.0 above. With generic examples: **21/21** scenarios, 0 duplicates, 0 invented entities, citations 242/242, bid leveling exact, spec compliance **precision 0.929 / recall 0.929** (false alarm: S10 2.2.A, the model listed "seed-oil based" as a separate part; missed: S11 2.2.B aluminum windings). Partial keyword gaps now escalate to the approver rather than blocking the award (D24). These are the numbers to quote.
