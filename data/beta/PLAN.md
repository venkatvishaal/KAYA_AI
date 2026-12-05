# Project Beta — Plan

## Why Beta exists
Judges will run Amber Conductor on examples it has never seen. Project Alpha was written by the same people who wrote the agent, so its 22/22 is not a blind result. Beta is the blind test: a second synthetic project, built by a teammate who does not work on the agent, in the same file formats but with different content and different ways of writing things.

## Rules (read first)
1. **Builder isolation.** The Beta builder does not edit `amber/`, `specialists/`, `amber/prompts/`, `eval/score.py` or `eval/run.py`, and does not run the agent on Beta while building it (no tuning the data to what the agent happens to handle).
2. **Agent isolation.** Nobody who works on the agent opens `data/beta/` or `eval/scenarios/beta/` until the first blind run is recorded (phase B9). After that, any agent fix must be re-tested on Alpha and logged.
3. **Free tier only**, same as the rest of the project. Synthetic data only: fictional companies and people marked "(synthetic)", emails on `example.com`, no confidential or client data, no copied text from real documents.
4. **Formats are fixed, content is free.** Follow [DATA_SPEC.md](DATA_SPEC.md) for files and fields (the agent's data model). Inside documents (bids, spec, product data, emails), vary wording, layout and style on purpose: that's what makes it a test.
5. **Write the answers before the run.** Ground truth (B7) and scenarios (B8) are finished and committed before the first eval run (B9). Results are recorded as they come, good or bad.

## Phases
| Phase | Name | Delivers | Depends on |
|---|---|---|---|
| B0 | Setup and isolation | Branch, tools working, rules agreed | — |
| B1 | Project design | `project.json`, `people.json`, `vendors.json`, `items.json`, a private list of planted problems | B0 |
| B2 | Specification | Spec section in `src/specs/*.md` | B1 |
| B3 | Bids | 5–8 bids in `src/bids/*.md`, different layouts | B1, B2 |
| B4 | Product data | One submittal per bidder in `src/submittals/*.md` | B2, B3 |
| B5 | Project records | `submittal_log.csv`, `purchase_orders.csv`, `schedule.csv`, `mailbox.json` | B1 |
| B6 | Event streams | `events/*.yaml` (at least 7) | B5 |
| B7 | Ground truth | `ground_truth/*.json` (5 files, shapes in [GROUND_TRUTH.md](GROUND_TRUTH.md)) | B2–B6 |
| B8 | Eval scenarios | `eval/scenarios/beta/*.yaml` (at least 15) | B7 |
| B9 | Validate, hand over, blind run | PDFs, validator passing, first eval run on Beta recorded | B8 |

Each phase has a ready-to-paste prompt in [PROMPTS.md](PROMPTS.md), with a Status table and a "Built so far" log updated after every phase (same handoff rule as the main project).

## Definition of done
- `python scripts/make_pdfs.py beta` and `python scripts/validate_data.py beta` pass.
- Every planted problem appears in `ground_truth/` with page numbers and exact quotes where relevant.
- `eval/scenarios/beta/` covers 1.1, 1.2 and 1.3 (see [SCENARIOS.md](SCENARIOS.md)).
- `python -m eval.run --project beta` has been run once with no agent changes beforehand; the result file is committed and summarized in [ISSUES.md](ISSUES.md) and the main README.
- [SOURCES.md](SOURCES.md) lists every public reference used.

## Files in this folder
| File | Purpose |
|---|---|
| [README.md](README.md) | Start here: what Beta is, who may read what |
| [PLAN.md](PLAN.md) | This file: rules, phases, definition of done |
| [PROMPTS.md](PROMPTS.md) | One prompt per phase, status, built-so-far log |
| [DATA_SPEC.md](DATA_SPEC.md) | Exact file formats, naming conventions, what to plant |
| [GROUND_TRUTH.md](GROUND_TRUTH.md) | The answer-key files and the fields the scorer reads |
| [SCENARIOS.md](SCENARIOS.md) | How to write Beta eval scenarios |
| [SOURCES.md](SOURCES.md) | Public references used (fill in) |
| [ISSUES.md](ISSUES.md) | Problems found while building and in the blind run |

## Effort
About one focused day for one person: B1–B6 half a day, B7–B8 two to three hours, B9 one hour plus the eval run (about 30 minutes on the free tier).
