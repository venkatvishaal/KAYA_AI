# Phase Prompts

One prompt per phase. Paste the phase's prompt into Claude Code (or another coding agent) from the repo root, in order.

## How to use
1. Check **Status** below; run the first phase that isn't `done`.
2. Paste the **Common preamble** followed by that phase's prompt.
3. When the phase passes its acceptance checks, the agent follows the **Handoff rule**.

## Handoff rule (every phase ends with this)
At the end of a phase, before stopping:
1. Set the phase to `done` in **Status**, with the date.
2. Add a short entry under **Built so far**: modules and their public functions, CLI commands, file paths, test command, anything that differs from the docs.
3. **Rewrite the next phase's prompt** so it matches what was actually built: real module names, real function signatures, real data paths, and any work carried over. Delete instructions that no longer apply.
4. Record anything that didn't work, hit a free-tier limit, or was skipped in `docs/ISSUES.md`, and tell the user.
5. Update `docs/ARCHITECTURE.md` / `docs/DESIGN.md` if the design changed, and add a `docs/DECISIONS.md` entry for it.
6. Update `docs/ATTRIBUTION.md` for anything new you used.

---

## Status
| Phase | Name | Status | Date |
|---|---|---|---|
| 0 | Setup and skeleton | done (DB role pending: user runs scripts/setup_db.py) | 2026-12-05 |
| 1 | Schemas and synthetic data | done (Beta to be built by a teammate) | 2026-12-05 |
| 2 | Durable core | not started | |
| 3 | Project tools | not started | |
| 4 | Specialist agents | not started | |
| 5 | Conductor | not started | |
| 6 | Long-running simulation | not started | |
| 7 | MCP server and dashboard | not started | |
| 8 | Evaluation harness | not started | |
| 9 | Packaging and submission | not started | |

## Built so far
### Phase 0 (2026-12-05)
- **Layout:** `amber/{core,tools,conductor,sim,prompts}`, `specialists/`, `dashboard/`, `eval/{scenarios,results}`, `data/`, `scripts/`, `tests/`. Packages have `__init__.py`.
- **Env:** venv at `.venv/` (run things with `.venv\Scripts\python`). `pip install -e ".[dev]"`. Deps in `pyproject.toml` incl. `psycopg[binary]`.
- **`amber/config.py`:** `ROOT`, `LLM_FALLBACKS`, `GEMINI_API_KEYS` (list), `GEMINI_MODELS` (list), `GROQ_*`, `OLLAMA_MODEL`, `DATABASE_URL`, `BASE_URLS`, `CONF_UNKNOWN_BELOW=0.4`, `CONF_HUMAN_BELOW=0.7`, `LLM_TIMEOUT_S`, `LLM_MAX_TRIES_PER_ENDPOINT=3`, `RATE_LIMIT_COOLDOWN_S=60`, `JOB_MAX_STEPS`, `JOB_MAX_LLM_CALLS`.
- **`amber/llm.py`:** `complete(messages, schema=None, *, endpoints=None, client_factory=..., sleep=...) -> (str | BaseModel, meta)`. `meta = {provider, model, key_index, tokens_in, tokens_out, cost_usd, latency_ms}`. Raises `LLMError`. `Endpoint(provider, model, api_key, key_index)`, `endpoints_from_config()`, `reset_state()`. Fallback order and rules in TOOLS.md.
- **CLI:** `python -m amber doctor` (Python, each key×model, JSON mode, database).
- **DB:** `scripts/setup_db.py` creates role/db `amber` from `DATABASE_URL` (prompts for superuser password). Not run yet.
- **Tests:** `tests/test_llm.py` (9 tests: key switching, cooldown, bad key, 503 retry, schema repair). Note: `openai` 3.x uses `httpx2`, not `httpx`.
- **Differs from docs:** default model is `gemini-3.8-flash` (2.5 retired for new keys); storage switched to PostgreSQL (DECISIONS D12).
- **After phase 0:** `scripts/setup_db.py` was run; role and database `amber` exist; doctor shows database OK.

### Phase 1 (2026-12-05)
- **`amber/schemas.py`:** `Strict` base (extra=forbid). Evidence: `Citation`, `Finding` (non-`unknown` needs a citation), `SpecialistResult`. Project data: `LineItem`, `Allowance`, `Package`, `Project`, `LeavePeriod`, `Person`, `Vendor`, `SubmittalRow`, `PurchaseOrderRow`, `Activity`, `Email`, `SimEvent` (+`SimEventType`). Runtime: `Risk`, `Step`, `Plan`, `Event` (+`EventType`), `Question`, `Escalation`, `ActionRecord`, `ScheduleRisk`, `Report`.
- **`amber/project_data.py`:** `project_dir(name)` (validates name, blocks traversal), `load(project) -> ProjectData` (+`.documents()` lists the 9 PDFs), `load_events(project, stream)`.
- **Data `data/alpha/`:** project.json (package SWGR-480, budget 1,250,000, need-by 2027-03-15, 4 allowances, approval limits), people.json (4 people; P2 on leave days 5–9 → P3), vendors.json (8 synthetic vendors), items.json (6 items with aliases), submittal_log.csv (5 rows), purchase_orders.csv (5 POs), schedule.csv (17 activities), mailbox.json (10 emails), specs/ (1 PDF, 3 pages), bids/ (4 PDFs), submittals/ (4 PDFs), events/ (7 streams), ground_truth/ (5 files). Document Markdown sources in `data/alpha/src/`.
- **Scripts:** `scripts/make_pdfs.py <project>`, `scripts/validate_data.py <project>` (Alpha: OK). `scripts/` is a package so tests can import it.
- **Docs:** `data/sources.md`, `data/beta/README.md` (brief for the teammate building Beta). DATA.md "As built" section; DESIGN §8 escalation timing made exact.
- **Tests:** 23 passing (`tests/test_llm.py`, `tests/test_schemas_and_data.py`).
- **Differs from docs:** schedule is CSV, not MS Project XML; event bodies are inline (`body`), not separate files.

---

## Common preamble (paste before every phase prompt)
```
You are building "Amber Conductor", a Track 01 entry (challenges 1.1, 1.2, 1.3) for the Kaya AI Grand Challenge.
Read these first: docs/PLAN.md, docs/ARCHITECTURE.md, docs/DESIGN.md, docs/DECISIONS.md, docs/SECURITY.md, docs/DATA.md, docs/EVAL.md, docs/TOOLS.md, and the "Built so far" section of docs/PROMPTS.md.
Rules:
- Free-tier tools only (docs/TOOLS.md). If something doesn't work or hits a limit, stop, write it in docs/ISSUES.md, and tell me. Don't switch to a paid service.
- Python 3.12. Keep it simple: no agent frameworks, no abstractions nobody needs.
- Every claim needs a citation; never invent vendors, part numbers, prices or sources (docs/DESIGN.md §5).
- Deterministic logic (dates, money, spec values, CPM, conflicts) is code, not LLM.
- Add pytest tests for new logic. Run them before you finish.
- Follow docs/SECURITY.md; pass its checklist (§11) before finishing.
- New design choice → add an entry to docs/DECISIONS.md. New library, model or data source → add it to docs/ATTRIBUTION.md.
- Never read data/beta/ or any ground_truth/ while writing prompts or code (except in phase 8's scorer).
- When the phase is done, follow the Handoff rule in docs/PROMPTS.md.
```

---

## Phase 0 — Setup and skeleton
```
Goal: a runnable skeleton with a working free-tier LLM client.

Do:
1. Create the layout from docs/ARCHITECTURE.md: amber/ (core/, tools/, conductor/, sim/, prompts/), specialists/, dashboard/, eval/, data/, tests/.
2. pyproject.toml with the libraries in docs/TOOLS.md. Create a venv and install. `pip install -e .`
3. .env.example with LLM_PROVIDER, LLM_FALLBACKS, GEMINI_API_KEY, GROQ_API_KEY, model names per provider. .gitignore with .env, data/runs/, .venv/.
4. amber/config.py: load .env, thresholds from docs/DESIGN.md §4.
5. amber/llm.py: complete(messages, schema=None) -> (parsed, meta). OpenAI-compatible client, base URL per provider, JSON mode, Pydantic validation with one retry, backoff on 429 then fall back to the next provider. meta = provider, model, tokens, cost_usd (0 on free tier, but record tokens), latency_ms.
6. `python -m amber doctor`: checks Python version, .env keys present, one tiny call per configured provider, prints a table of OK/FAIL.
7. git init and a first commit.

Acceptance:
- `python -m amber doctor` shows at least one provider OK.
- `pytest` passes (test llm.py with a fake client: JSON validation, retry, fallback).

Ask me for API keys if none are set. Tell me which free providers worked.
```

## Phase 1 — Shared schemas and synthetic data
```
Goal: the shared schemas and the Project Alpha dataset with planted problems.

Already built (phase 0): amber/config.py (config.ROOT for paths), amber/llm.py complete(). Run Python with .venv\Scripts\python. No database needed in this phase.

Do:
1. amber/schemas.py with every model in docs/DESIGN.md §1, plus Risk, Event, Escalation, Question, Report.
2. Build data/alpha/ exactly as listed in docs/DATA.md: project.json, people.json, vendors.json (clearly synthetic names, example.com emails), items.json with aliases, submittal_log.csv, purchase_orders.csv, schedule.xml (or schedule.csv) with predecessors, mailbox.json, specs/, bids/ (at least 4 for the switchgear package), submittals/.
3. Write PDF text in data/alpha/src/*.md and generate PDFs with a script scripts/make_pdfs.py (fpdf2).
4. Plant every problem in docs/DATA.md "Planted problems" and record each in data/alpha/ground_truth/*.json.
5. data/alpha/events/standard_week.yaml and at least 3 more event streams (late reply, tool failures, restart, date slip, price expiry, approver leave).
6. data/sources.md listing public sources used as models.
7. Write data/beta/README.md describing what a teammate must build for the held-out project (different equipment and vendors, same file formats). Don't build Beta yourself.
8. scripts/validate_data.py: loads every file into the schemas; checks every item_id exists in items.json, every vendor in vendors.json.

Acceptance:
- `python scripts/validate_data.py alpha` passes.
- tests for schema round-trips.
```

## Phase 2 — Durable core
```
Goal: the event store, idempotent executor and approval queue that make 1.3 work.

Database: local PostgreSQL 18 via psycopg 3 (installed), DATABASE_URL from amber.config (DECISIONS D12, SECURITY.md §4 and §5a). The role `amber` and database `amber` exist and `python -m amber doctor` shows database OK.

Already built (phases 0–1), use these, don't redefine:
- amber/schemas.py: Event (run_id, job_id, type: EventType literal of the DESIGN §7 names, payload dict, sim_time, wall_time), Risk enum (read/reversible/external/irreversible), Person (person_id, role, delegate, leave: [LeavePeriod start/end]), Project.approval_limits_usd (role -> max USD), Project.sim_start. All models forbid unknown fields.
- amber/project_data.py: load("alpha") -> ProjectData(project, people, vendors, items, submittals, purchase_orders, activities, mailbox). Never reads ground_truth/.
- Alpha facts for tests: P2 procurement_director on leave 2026-12-11..2026-12-15, delegate P3 (deputy_procurement_manager, limit 1,500,000). Sim day 1 = 2026-12-07.

Do (docs/DESIGN.md §2, §3, §7):
1. amber/core/schema.sql + amber/core/db.py: connect() from config.DATABASE_URL; migrate() runs schema.sql idempotently (CREATE ... IF NOT EXISTS). Tables: runs (run_id, project, created), events (id bigserial, run_id, job_id, type, payload jsonb, sim_time, wall_time), actions (run_id, idem_key, action_type, target, status intended/completed/failed, result jsonb, approval_id; UNIQUE(run_id, idem_key)), approvals (approval_id, run_id, job_id, idem_key, requested_role, routed_to person_id, status, decided_by, reason). Every table has run_id. A trigger rejects UPDATE/DELETE on events (SECURITY.md §5a.6). Parameterized queries only.
2. amber/core/store.py: new_run(project) -> run_id, append(Event) -> id, events_for(run_id, job_id=None), rebuild_state(run_id, job_id) -> dict (steps status, pending approvals, completed action keys).
   Tests: each test makes a new run_id; rows are never deleted (events are append-only), so don't assert on global counts — always filter by run_id.
3. amber/core/executor.py: idem_key(job_id, action_type, target, key_fields) per DESIGN §3; execute(run_id, job_id, action_type, target, payload, key_fields, fn, verify=None, approval_id=None). Inserts the key in `actions` inside a transaction (the unique constraint wins races between processes), appends ActionIntended, runs fn only if the key isn't completed, appends ActionCompleted. Same key again returns the stored result. recover(run_id): for intended-not-completed actions call verify(); if it says done, mark completed without re-running.
4. amber/core/approvals.py: request(run_id, job_id, idem_key, amount_usd, sim_date) picks the lowest role whose limit covers the amount, finds that person, and if they're on leave on sim_date routes to their delegate (follow the delegate chain, stop on loops). list_pending(), approve(), reject(). An approval is bound to one idem_key (SECURITY §3.4).
5. amber/core/log.py: render(run_id, job_id) -> readable action log lines from events.
6. A demo/test with two fake actions: kill between intent and completion (simulate by raising after ActionIntended), restart (new process or reset in-memory state), recover → each side effect happened exactly once.
4. amber/core/log.py: human-readable action log rendered from events.
5. A tiny in-memory demo: two fake actions, kill between intent and completion, restart, confirm one execution each.

Acceptance:
- tests: same key twice → one side effect; crash between intent and completion → exactly one side effect after recovery; state rebuilt from events equals state before restart; approval to an approver on leave goes to the delegate.
```

## Phase 3 — Project tools
```
Goal: risk-tagged tools over the project data.

Do:
1. amber/tools/base.py: a Tool has name, risk (DESIGN §2), input/output schemas, run(). A registry lists them.
2. Tools: mailbox (list_threads, read, draft [reversible], send [external, via executor]), files (list, read_pdf_pages with page numbers), submittal_log (query, update [reversible, stores before value]), purchase_orders (query, issue [irreversible]), schedule (load, critical_path, float_for(item_id)).
3. schedule.py: CPM forward/backward pass in plain Python; supports finish-to-start with lag at least.
4. items.py: resolve(alias) -> LineItem using items.json aliases, with fuzzy match only as a suggestion that needs confirmation (confidence < 0.7).
5. Mock mailbox is stored in Postgres (tables with run_id); send() is idempotent through the executor; injected failures come later from the simulator, so add a failure hook now.

Acceptance:
- tests: CPM on a hand-checked 6-activity network; float for the two late submittals in Alpha matches ground truth; send() twice with the same key sends once; issue() refuses to run without an approval id.
```

## Phase 4 — Specialist agents
```
Goal: four specialists, each a standalone MCP server with structured output and citations.

Do, for each of bid_leveling, spec_compliance, lead_time, schedule_risk (in that order; stop after the first two if time is short):
1. specialists/<name>/core.py: pure function run(input) -> SpecialistResult (DESIGN §1). LLM only extracts fields from documents into schemas; comparisons, totals and verdicts are code.
2. specialists/<name>/server.py: FastMCP server exposing the function as a tool.
3. Citation check (DESIGN §5): every quote must be found in the source page; otherwise downgrade to unknown.
4. Confidence from evidence (DESIGN §4), not from the LLM.
Specifics:
- bid_leveling: common scope matrix, exclusions and conditions with citations, leveled totals (add allowances for excluded scope from project.json), recommendation with reasons.
- spec_compliance: per spec requirement → complies / deviation / missing, citing both spec and submittal.
- lead_time: P50/P80 range from vendor quotes, PO dates and data/sources.md references; say which drivers. Never a single number.
- schedule_risk: uses tools/schedule.py float + PO promised dates; ranks items; suggests action.
5. prompts in amber/prompts/<name>_extract.md.

Acceptance:
- Each server runs: `python -m specialists.<name>.server` and responds in MCP Inspector (if Node is available) or via a pytest MCP client.
- On Alpha: bid_leveling finds the hidden exclusion; spec_compliance finds the 50 kA vs 65 kA deviation and the missing seismic cert, each with page citations.
- Report cost and latency per call.
```

## Phase 5 — Conductor
```
Goal: the agent that takes any job in plain English and runs it (1.1 + 1.2).

Do:
1. amber/conductor/planner.py: job text + project summary + tool/specialist registry → Plan (DESIGN §1). Prompt in amber/prompts/planner.md. Risk on each step comes from the registry, not the LLM.
2. context.py: compares what the plan needs with what the data has → missing_context and Questions. Vague jobs must ask, not guess.
3. router.py: picks the specialist by declared capability; calls it through MCP (stdio) and records SpecialistCalled/Returned.
4. runner.py: executes steps in dependency order through the executor and approvals; read/reversible run automatically; external/irreversible/low-confidence wait.
5. conflicts.py: rules C1–C5 from DESIGN §6 as plain functions over SpecialistResults → Escalations.
6. report.py: JSON report (DESIGN §10) + Markdown render; every line cites events or sources.
7. CLI: `python -m amber run --project alpha --job "<text>" [--auto-approve]`.

Acceptance:
- "Chase every submittal more than a week late, update the log as vendors reply, and tell me which ones put the schedule at risk" works on Alpha.
- "Get the 480 V switchgear package for Project Alpha ordered by 2027-03-15 within budget" calls bid leveling, compliance and lead time, triggers C1 or C2 from the planted data, and asks before issuing a PO.
- A job type not mentioned anywhere in the code (e.g. "list RFIs I should raise on the switchgear spec") produces a sensible plan.
```

## Phase 6 — Long-running simulation
```
Goal: days of events, failures and restarts with no duplicates (1.3).

Do:
1. amber/sim/clock.py: simulated clock stored as events; business-day helpers.
2. amber/sim/replayer.py: loads data/<project>/events/*.yaml; advance(hours) delivers due events as ExternalEventReceived.
3. Fault injection: tool_failure (N failures then success), restart (process exits; next run recovers from the DB).
4. Timers: reminder ladder and leave/delegate rules from DESIGN §8.
5. Re-planning: on date_slip / price_change / vendor_reply, re-plan only affected steps (DESIGN §9); store the diff in PlanRevised.
6. CLI: `python -m amber sim --project alpha --job "<text>" --events standard_week.yaml --until "day 10"`, and `python -m amber resume --run <id>`.

Acceptance:
- tests: restart during send → one email; tool fails twice then succeeds → one email; no reply → reminder 1, reminder 2, escalation at the right sim times; approver on leave → delegate; date slip → only affected steps re-planned.
- A full standard_week run prints a timeline.
```

## Phase 7 — MCP server and PM dashboard
```
Goal: Amber (or any MCP client) can drive the conductor; a PM can see and approve.

Do:
1. amber/server.py (FastMCP): submit_job, job_status, list_approvals, approve, reject, advance_clock, get_report, get_log. All return JSON.
2. dashboard/app.py (Streamlit) reading the Postgres database for a chosen run_id: approval queue with approve/reject buttons (batch approve), plan with step status, conflicts side by side, timeline of sim days, action log, cost/latency.
3. Config snippet in README for connecting from Claude Desktop.

Acceptance:
- The switchgear job can be run end to end through the MCP server only.
- `streamlit run dashboard/app.py` shows a live run; approving in the dashboard unblocks the agent.
```

## Phase 8 — Evaluation harness
```
Goal: numbers for accuracy (40% of the score). Follow docs/EVAL.md.

Do:
1. eval/scenarios/*.yaml: at least 20 scenarios across 1.1, 1.2, 1.3 as listed in EVAL.md.
2. eval/run.py: runs each scenario under a fresh run_id with its approve_policy, scores every metric, writes eval/results/<date>.md/.json with commit, model and provider.
3. Run on Alpha; fix failures by improving prompts or code, not by special-casing scenarios.
4. Ask a teammate to build data/beta/ per data/beta/README.md if not done; then run on Beta once, without changing anything first. Record the result honestly.
5. Tune confidence thresholds in config.py on Alpha only.

Acceptance:
- Results table produced for Alpha and Beta; duplicate actions = 0; invented entities = 0.
```

## Phase 9 — Packaging and submission
```
Goal: something judges can run in minutes, plus the video and deck material.

Do:
1. README.md: what it is, 3-command quickstart (install, set free API key, run demo), how to connect via MCP, models used, cost and time per run (from eval), results table, data sources, limits.
2. One command demo: `python -m amber demo` runs the switchgear job on Alpha with standard_week events and opens the dashboard.
3. docs/DEMO_SCRIPT.md: 5-minute video script — the job in plain English, plan, specialists, conflict caught, approval, kill and restart with no duplicate, vendor slip and re-plan, final report, eval table.
4. docs/DECK.md: 8–10 slide outline — problem, user, what it does, architecture, trust (citations, confidence, approvals), long-running reliability, results, cost, roadmap for Round 2.
5. Fresh-clone test: clone into a temp folder, follow the README exactly, fix anything that breaks.

Acceptance:
- Fresh clone runs the demo with only a free API key.
- All tests and the eval pass.
```
