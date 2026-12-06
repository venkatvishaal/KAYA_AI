# Implementation Plan: Amber Conductor (Track 01: 1.1 + 1.2 + 1.3)

## What we are building
**Amber Conductor**: a general-purpose construction agent, exposed as an MCP server. You give it a job in plain English and it:
1. plans the steps and checks what context is missing (1.1),
2. hands steps to specialist agents and catches it when they disagree (1.2),
3. survives days of simulated events, failures and restarts without ever doing the same action twice (1.3),
4. asks a person before anything it can't undo, and logs every step with its source.

Demo project: **Project Alpha**, a data center with a 480 V switchgear package that must be on site by **2027-03-15**.

## Judging weights (from the Resources page)
| Criterion | Weight | Our answer |
|---|---|---|
| Accuracy | 40% | Evaluation harness (EVAL.md) with scored scenarios on unseen inputs |
| Customer value | 30% | Real PM jobs: chase submittals, buy switchgear, flag schedule risk |
| Trustworthiness | 20% | Citations on every claim, confidence scores, escalate when unsure, no invented facts |
| Build quality | 10% | One-command setup, free-tier models, cost and latency logged per run |

The Resources page says: "not sure, check with a human" beats a confident wrong answer. Every phase follows this.

## Phases
Each phase has a prompt in [PROMPTS.md](PROMPTS.md). Run them in order. At the end of each phase, update PROMPTS.md (see "Handoff rule" in that file).

| # | Phase | Delivers | Depends on |
|---|---|---|---|
| 0 | Setup and skeleton | Repo layout, config, LLM client on free-tier providers, smoke test | — |
| 1 | Shared schemas and synthetic data | Pydantic schemas, Project Alpha dataset, a second held-out project | 0 |
| 2 | Durable core | Event store, job state, idempotent action executor, approval queue, action log | 1 |
| 3 | Project tools | Mailbox, files, submittal log, PO, schedule with critical-path math; every tool risk-tagged | 2 |
| 4 | Specialist agents | Bid leveling, spec compliance, lead time, schedule risk; each its own MCP server | 1, 3 |
| 5 | Conductor (agent brain) | Planner, missing-context check, specialist routing, conflict rules, escalation, report | 2, 3, 4 |
| 6 | Long-running simulation | Simulated clock, event replayer, fault injection, follow-up timers, re-planning | 5 |
| 7 | MCP server and PM dashboard | Amber Conductor as an MCP server; Streamlit dashboard for approvals, trail, timeline | 5, 6 |
| 8 | Evaluation harness | 20+ scenarios, scoring, results table for the deck | 6, 7 |
| 9 | Packaging and submission | README, one-command run, cost/latency table, demo script, deck outline | 8 |

### If time runs short, a submittable cut
Phases 0, 1, 2, 3, 4 (bid leveling and spec compliance only), 5, 9. Phase 6 can be reduced to a restart test, phase 7 to the MCP server only, phase 8 to 5 scenarios.

## Definition of done (whole project)
- `python -m amber run --job "<plain English>"` completes a job on Project Alpha end to end.
- The same command on the held-out project works without code changes.
- Killing the process mid-job and restarting produces zero duplicate side effects.
- Every claim in the final report links to a source (file, page, row, email id).
- Every answer has a confidence score; low-confidence answers go to the approval queue.
- The evaluation harness prints a scored table.
- README states the models used, cost per run and time per run.

## Submission checklist (Devpost)
- [x] Track and challenge: Track 01, challenges 1.1, 1.2 and 1.3; Student division (also select it on Devpost) — **team**
- [ ] Public repo link with README — README ready; **team** creates the GitHub repo and pushes
- [ ] Demo video, 5 minutes max — script ready in docs/DEMO_SCRIPT.md; **team** records
- [ ] Pitch deck, 8 to 10 slides — outline ready in docs/DECK.md; **team** designs
- [ ] Team names and affiliations — **team** fills README "Team" and docs/ATTRIBUTION.md
- [x] Code: phases 0–9 built and tested (120 tests, eval 22/22 on Alpha)
