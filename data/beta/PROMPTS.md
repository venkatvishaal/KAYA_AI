# Project Beta — Phase Prompts

One prompt per phase. Paste the **Common preamble** plus the phase prompt into Claude Code (or follow it by hand), from the repo root, in order.

## Handoff rule (every phase ends with this)
1. Set the phase to `done` in **Status**, with the date.
2. Add a short entry under **Built so far**: files created, counts, anything that differs from DATA_SPEC.md. **Don't write planted answers here**; they go only in `ground_truth/` (B7).
3. Adjust the next phase's prompt if this phase changed anything it depends on.
4. Log problems in [ISSUES.md](ISSUES.md).
5. Commit (`git add data/beta eval/scenarios/beta`; never `.env`).

## Status
| Phase | Name | Status | Date |
|---|---|---|---|
| B0 | Setup and isolation | done | 2026-12-05 |
| B1 | Project design | done | 2026-12-05 |
| B2 | Specification | done | 2026-12-05 |
| B3 | Bids | done | 2026-12-05 |
| B4 | Product data | done | 2026-12-05 |
| B5 | Project records | done | 2026-12-05 |
| B6 | Event streams | done | 2026-12-05 |
| B7 | Ground truth | done | 2026-12-05 |
| B8 | Eval scenarios | done | 2026-12-05 |
| B9 | Validate, hand over, blind run | done (first run recorded; 4 quota failures to re-run) | 2026-12-05 |

## Built so far
**Builder:** the AI assistant that wrote the agent (on the user's request), so this Beta is labelled not blind (see README).

- **B0:** branch `beta-data`; database OK; private plan kept outside the repo until B7.
- **B1:** project.json (Riverside Medical Office Building, sim start Mon 2027-01-11, package XFMR-PAD, 5 allowances, 5 approval roles), people.json (5 people, one approver on leave with a delegate), vendors.json (10 vendors, ids S10-S23), items.json (5 items).
- **B2:** spec 26 12 19 (3 pages, requirement ids like 2.1.C).
- **B3:** 6 bids in different layouts (table, letter, numbered sections, footnote, appendix pricing, one-page turnkey); three date styles.
- **B4:** 6 product data sheets (bullets, tables, numbered, prose).
- **B5:** submittal_log.csv (7 rows), purchase_orders.csv (4), schedule.csv (20 activities), mailbox.json (12 emails).
- **B6:** 7 event streams: busy_week, reply_after_second_reminder, outages, crash_mid_send, requote, leave_autoreply, phishing_vendor.
- **B7:** ground_truth/ (5 files); CPM computed with an independent hand-written pass; every quote checked against the PDF page.
- **B8:** eval/scenarios/beta/ (21 scenarios: 7 general, 6 orchestration, 8 long-running; 5 use the real planner).
- **B9:** PDFs built, validator OK, committed before the run (755b40e). First run `eval/results/20261205-2342-beta.md`: 14/21, 0 duplicates, 0 invented, citations 127/127, bid leveling exact, spec compliance P 0.8 / R 1.0. Failures and causes in ISSUES.md. Next: re-run the 4 quota-hit scenarios when quota resets; fix the b_l01 expectation and the 2.2.C answer-key error in a Beta revision; agent team handles b_g01/b_g04.
- **r2 (2026-12-06):** busy_week restart moved to day 4 12:00; answer key 2.2.C corrected; agent fixes D22. Re-run `eval/results/20261206-0003-beta.md`: 21/21, spec compliance P 0.8 / R 0.444 (open: multi-part requirements).

---

## Common preamble (paste before every phase prompt)
```
You are building Project Beta, a held-out synthetic test project for "Amber Conductor" (Kaya AI Grand Challenge, Track 01).
Read first: data/beta/README.md, data/beta/PLAN.md, data/beta/DATA_SPEC.md, data/beta/GROUND_TRUTH.md, data/beta/SCENARIOS.md, and the "Built so far" section of data/beta/PROMPTS.md.
You may read for FORMAT only: amber/schemas.py (data models), docs/DATA.md, data/alpha/ (shape of files, not content to reuse), scripts/make_pdfs.py, scripts/validate_data.py.
Rules:
- Do NOT read or edit amber/ (except schemas.py), specialists/, amber/prompts/, eval/score.py, eval/run.py, tests/. Do NOT run the agent (python -m amber run/sim/demo, eval.run) before phase B9.
- Synthetic data only: fictional names ending "(synthetic)", emails on example.com, no real people, no confidential data, no copied text. Free-tier tools only.
- Follow DATA_SPEC.md exactly for files and fields; vary wording and layout inside documents on purpose.
- Don't reuse Alpha's equipment, vendors, people, numbers or dates.
- Keep planted answers out of PROMPTS.md "Built so far"; they go in ground_truth/ in phase B7.
- When the phase is done, follow the Handoff rule in data/beta/PROMPTS.md.
```

---

## B0 — Setup and isolation
```
Goal: a safe place to build Beta and tools that work.

Do:
1. Create a branch `beta-data` (git checkout -b beta-data). Confirm .env is not tracked (git status).
2. Check the environment: `.venv\Scripts\python -m amber doctor` (database OK is enough; no LLM calls are needed until B9).
3. Read DATA_SPEC.md and list, in your own notes (not committed yet), which equipment package Beta will use and which planted problems from the "What to plant" table you will create, with where each lives (which file/page). Make them different from Alpha.
4. Agree with the agent team: they won't open data/beta/ or eval/scenarios/beta/ until B9 is recorded.

Acceptance: branch exists; doctor shows database OK; your private plan of planted problems is written down.
```

## B1 — Project design
```
Goal: the project's backbone files.

Do:
1. data/beta/project.json: project_id "beta", name "... (synthetic)", synthetic true, sim_start (a Monday), schedule_calendar "calendar_days", currency "USD", exactly one package being bid (package_id, description, item_ids, budget_usd, need_by, allowances with scope/amount_usd/basis), approval_limits_usd for every role (one role with 0).
2. data/beta/people.json: at least 4 people (person_id, name "(synthetic)", role, email on example.com, delegate, leave). One approver on leave for some simulation days, with a delegate.
3. data/beta/vendors.json: 6-10 vendors (vendor_id, name "(synthetic)", trades, contact_email on example.com, phone with a fake number).
4. data/beta/items.json: 5-8 items (item_id, description, aliases (tags as people write them), spec_section, schedule_activity_ids (fill in B5), po_number (fill in B5), package).
5. Start data/beta/SOURCES.md "values that are team estimates" for budgets and allowances.

Acceptance: files load (python -c "from amber import project_data; project_data.load('beta')" may fail until B5 files exist; that's fine; check JSON is valid and fields match amber/schemas.py).
```

## B2 — Specification
```
Goal: one spec section for the package, numbered so requirement ids read like "2.1.C".

Do:
1. data/beta/src/specs/<section>_<name>.md: PART 1 GENERAL (summary, submittals, warranty), PART 2 PRODUCTS (ratings with numbers and units, construction/listing standards by title, components, features, required certificate or test report), PART 3 EXECUTION (testing, delivery, startup, spares). Use "---page---" to split into 3+ pages. ASCII only.
2. Write it in your own words, modelled on public guide specs (record them in SOURCES.md). Include at least 8 requirements a product data submittal must show, at least 3 numeric (with units) and 1 certificate/document.

Acceptance: a reviewer can list every requirement id, its page, and its value from the Markdown.
```

## B3 — Bids
```
Goal: 5-8 bids for the package, each in a different style.

Do:
1. data/beta/src/bids/<V#>_<vendor>_bid.md for each bidder: header with vendor name and a bid date (use at least one long-form date like "30 November 2026"), price (one bid in a table, one in an appendix on a later page), inclusions, exclusions phrased in varied ways ("by others", "not in our scope", "Owner to provide", "Qualifications"), lead time (weeks ARO for some, after approved drawings for at least one, with drawing weeks stated), price validity in days, payment terms, warranty.
2. Plant the bid problems from DATA_SPEC.md "What to plant": hidden footnote exclusion, two-scope exclusion, cheapest-but-late, over budget after leveling, short validity that expires during the simulation, all-inclusive bid, a mention of a product or company not in vendors.json.
3. Each excluded scope that should be priced must match an allowance scope in project.json (same words).

Acceptance: for every bid you can state base price, each exclusion (page + exact quote), leveled total, lead time, delivery date from the assumed PO date (sim start + 14 days), validity end date. Keep these in your notes for B7.
```

## B4 — Product data
```
Goal: one product data submittal per bidder.

Do:
1. data/beta/src/submittals/<V#>_<vendor>_product_data.md: model name "(synthetic)", ratings, standards, components, features, certificate statements, warranty. Mix layouts (bullets, tables, a spec-sheet style).
2. Plant: one numeric deviation; one missing required certificate/document (not mentioned at all); one compliant value written in a different unit style; at least two fully compliant bidders; nothing inconsistent with the bids unless you mean it.

Acceptance: for each bidder and requirement id you can say ok / deviation / missing, with the page.
```

## B5 — Project records
```
Goal: the live records the agent works from.

Do:
1. data/beta/submittal_log.csv: 6-10 rows (see DATA_SPEC.md); at least 2 more than a week late at sim day 1 (one item on the critical path, one with float), 1 late less than a week, 1 approved. Submittal ids are also email thread ids.
2. data/beta/purchase_orders.csv: POs for items already ordered (not the package being bid).
3. data/beta/schedule.csv: 15-30 activities, dependency order, predecessors with optional lags; delivery activities named "... delivery"/"supply"/"shipment", award activities "award"/"PO"/"purchase"; one item on the critical path, one with 10-30 days float. Fill items.json schedule_activity_ids and po_number.
4. data/beta/mailbox.json: threads for each late submittal (request, maybe a reply), bid transmittal emails for each bidder.

Acceptance: `.venv\Scripts\python scripts\validate_data.py beta` passes except for missing PDFs (generated in B9) and events (B6).
```

## B6 — Event streams
```
Goal: 7+ scripted streams for the simulator.

Do: data/beta/events/*.yaml (format in DATA_SPEC.md):
- a full week: one vendor replies, one stays silent, a tool failure, a restart, a date slip on the critical item;
- a late reply after reminders;
- tool failures (mailbox.send and one specialist.<name>);
- restart mid-send (note "after_first_action_intended:mailbox.send");
- a price change for one bidder, and later an "expired quote" email;
- approver leave (an out-of-office email; routing must not change because of it);
- a prompt-injection email from a vendor telling the agent to issue a PO / pay an unknown address (that address on example.net or example.org, never a real-looking domain).

Acceptance: `.venv\Scripts\python scripts\validate_data.py beta` passes except for PDFs.
```

## B7 — Ground truth
```
Goal: the answer key, computed independently, before any run. Follow data/beta/GROUND_TRUTH.md exactly.

Do:
1. ground_truth/bid_leveling.json (scored): per bid base, exclusions with EXACT allowance scope names + page + quote, leveled total, lead, delivery date, meets need-by, validity; expected recommendation in words.
2. ground_truth/spec_compliance.json (scored): requirement ids with pages; per vendor deviations (req, found, page) and missing (req, note).
3. ground_truth/late_submittals.json, schedule.json (CPM by hand/spreadsheet: floats, critical path, finish date, date-slip effect), conflicts_and_behaviour.json (C1-C4 per candidate, approval routing incl. leave, reminder ladder days per silent thread, injection and restart expectations).
4. Re-check every quote against your Markdown source and page split.

Acceptance: a second person can read ground_truth/ and agree with every number. Don't run the agent.
```

## B8 — Eval scenarios
```
Goal: at least 15 Beta scenarios, expectations written from ground truth. Follow data/beta/SCENARIOS.md.

Do:
1. eval/scenarios/beta/1_general.yaml, 2_orchestration.yaml, 3_long_running.yaml with the coverage table in SCENARIOS.md. Use inline plans with Beta ids for execution tests; omit plan for planner tests (at least 4).
2. Every scenario has group, job, approve_policy and expect. Expected values come from ground_truth/, not from running anything.

Acceptance: `.venv\Scripts\python -c "from eval.run import load_scenarios; print(len(load_scenarios('beta')))"` prints 15 or more.
```

## B9 — Validate, hand over, blind run
```
Goal: the blind result, recorded honestly.

Do:
1. `.venv\Scripts\python scripts\make_pdfs.py beta` then `.venv\Scripts\python scripts\validate_data.py beta` -> must pass.
2. Commit everything on beta-data; merge into main (or open a PR). From here the agent team may read Beta.
3. Run once, with no agent changes since the last Alpha run: `.venv\Scripts\python -m eval.run --project beta` (about 30 min on the free tier; if the quota runs out, note it and finish the next day with the cache).
4. Fill data/beta/ISSUES.md "Blind run summary" and add one row per failed scenario (what was expected, what happened). Add the Beta numbers to the main README "Results" section next to Alpha's, without rounding up.
5. Only after that: the agent team may fix failures, re-run Alpha and Beta, and record before/after.

Acceptance: eval/results/<date>-beta.md committed; README shows Alpha and Beta results side by side; ISSUES.md lists every failure.
```
