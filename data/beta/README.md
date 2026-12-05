# Project Beta — held-out test project

Project Beta checks that Amber Conductor works on data it has never seen, which is how judges will test it. It is a second synthetic project in the same file formats as Project Alpha.

> **Not a blind test.** This first version of Beta (Riverside Medical Office Building, transformer package) was built on request by the same AI assistant that wrote the agent, following PLAN.md and DATA_SPEC.md as written (including formats the author knew the agent might mishandle). It still tests different equipment, layouts, wording, dates, units and events, but a teammate-built Beta would be the stronger test.

## Who may read what
| Person | May read | Must not |
|---|---|---|
| **Beta builder** | Everything in `data/beta/`, `eval/scenarios/beta/`; for format only: `amber/schemas.py`, `docs/DATA.md`, `data/alpha/`, `scripts/` | Edit agent code (`amber/`, `specialists/`, `amber/prompts/`, `eval/score.py`, `eval/run.py`); run the agent on Beta before phase B9 |
| **Agent team** | This README only | Open anything else in `data/beta/` or `eval/scenarios/beta/` until the blind run (B9) is recorded |

## Start here
1. [PLAN.md](PLAN.md): why, rules, phases B0–B9, definition of done.
2. [PROMPTS.md](PROMPTS.md): one prompt per phase (paste into Claude Code or follow by hand), status table, built-so-far log.
3. [DATA_SPEC.md](DATA_SPEC.md): fixed file formats and conventions, what to make different from Alpha, what to plant.
4. [GROUND_TRUTH.md](GROUND_TRUTH.md): the answer-key files and the fields the scorer reads.
5. [SCENARIOS.md](SCENARIOS.md): how to write `eval/scenarios/beta/*.yaml`.
6. [SOURCES.md](SOURCES.md) and [ISSUES.md](ISSUES.md): fill in as you go.

## Checks before handing over
```
.venv\Scripts\python scripts\make_pdfs.py beta
.venv\Scripts\python scripts\validate_data.py beta
.venv\Scripts\python -m eval.run --project beta
```
The last command is the blind run (phase B9): run it once, with no agent changes, and record the result as it is.
