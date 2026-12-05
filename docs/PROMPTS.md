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
| 2 | Durable core | done | 2026-12-05 |
| 3 | Project tools | done | 2026-12-05 |
| 4 | Specialist agents | done | 2026-12-05 |
| 5 | Conductor | done | 2026-12-05 |
| 6 | Long-running simulation | done | 2026-12-05 |
| 7 | MCP server and dashboard | done | 2026-12-05 |
| 8 | Evaluation harness | done | 2026-12-05 |
| 9 | Packaging and submission | done (manual team steps listed below) | 2026-12-05 |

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

### Phase 2 (2026-12-05)
- **Database:** `amber/core/schema.sql` (tables `runs`, `events`, `actions`, `approvals`; triggers make `events` append-only incl. TRUNCATE), `amber/core/db.py` `connect()`, `migrate()` (advisory-locked, idempotent). CLI `python -m amber migrate`.
- **`amber/core/store.py`:** `new_run(conn, project, sim_start, note=None) -> run_id`, `get_run()`, `append(conn, run_id, job_id, type, payload, sim_time) -> id` (type validated), `events_for(conn, run_id, job_id=None) -> list[Event]`, `rebuild_state(conn, run_id, job_id) -> dict` (status, goal, plan, plan_version, steps, actions_completed/intended/failed, approvals_pending/decided, questions_open, timers_pending, conflicts, external_events, restarts, last_sim_time).
- **`amber/core/executor.py`:** `idem_key()`, `needs_approval(risk, preapproved_external)`, `execute(...)`, `run_keyed(...)` (same with a precomputed key), `pending_actions()`, `recover()`. Exceptions `ApprovalRequired`, `ActionBusy`, `ActionGaveUp`. Per-key Postgres session advisory lock (released automatically if the process dies), outbox row in `actions` (PK run_id+idem_key), verify-before-retry, `config.ACTION_MAX_ATTEMPTS = 5`. New event type `ActionFailed`.
- **`amber/core/approvals.py`:** `on_leave()`, `route(people, limits, amount, day) -> (role, person_id, reason)` (lowest role whose limit covers the amount; roles with limit 0 never approve; follows delegate chain past leave or too-low limits; raises `NoApproverAvailable`), `request()` (idempotent per key), `approve()`/`reject()` (only the routed person; only once), `list_pending()`, `is_approved()`.
- **`amber/core/log.py`:** `render(conn, run_id, job_id=None)` → lines like `day 1 09:00  [J1]  done: mailbox.send -> V8`. CLI `python -m amber log <run_id> [--job J]`.
- **Tests:** 39 passing. `tests/conftest.py` fixtures `conn`, `run_id`, helper `sim(day, hh, mm)`; DB tests skip if Postgres is down. Test rows stay in the DB (append-only), always filter by run_id.
- **Alpha routing facts:** emails → P1; PO 1.2M → P3 (deputy limit 1.5M); 2M on day 1 → P2; 2M during P2's leave → `NoApproverAvailable` (escalate).
- **Differs from docs:** see DECISIONS D14, D15.

### Phase 3 (2026-12-05)
- **`amber/tools/base.py`:** `ToolInput` (extra=forbid), `ToolContext(conn, run_id, job_id, data: ProjectData, sim_time, approval_id=None, preapproved_external=False)`, `Tool(name, description, risk, input_model, run)`, `register()` decorator, `get()`, `catalog()` (name, description, risk, input JSON schema; for the planner), `call(ctx, name, args)` (validates input, applies failure hook, seeds run state), `set_failures(run_id, tool, n)` (in-memory), `cite()`, `ensure_seeded()`. Errors: `ToolUnavailable`, `ToolInputError`.
- **Run-scoped state tables** (schema.sql): `run_seeded`, `mailbox_messages` (direction in/out, unique idem_key), `mailbox_drafts`, `submittal_state`, `po_state` (unique idem_key). Seeded from data/<project>/ on the first tool call of a run.
- **13 tools** (`import amber.tools` registers them; `amber.tools.call/catalog/set_failures/recovery_handlers`):
  - read: `schedule.cpm`, `schedule.float_for`, `items.resolve`, `files.list`, `files.read_pdf`, `mailbox.list_threads`, `mailbox.read_thread`, `submittal_log.query`, `purchase_orders.query`
  - reversible: `mailbox.draft`, `submittal_log.update` (key includes sim date so a status can flip back later)
  - external: `mailbox.send` (key = thread + purpose + sequence + recipients; body excluded so rewording can't send twice; recipients must be in vendors/people)
  - irreversible: `purchase_orders.issue` (key = package + item + vendor; amount excluded so a changed amount can't create a 2nd PO; PO number `PO-<key6>`)
- **Helpers for later phases:** `amber/tools/schedule.py` `cpm(activities)`, `offset_date()`; `amber/tools/items.py` `resolve(items, text) -> (item, confidence, suggestion)`; `amber/tools/files.py` `read_pdf_pages(root, rel, pages)`, `safe_path()` (only specs/bids/submittals; never ground_truth/); `amber/tools/mailbox.py` `receive(ctx, ...)` for the simulator to deliver inbound mail (not a tool); `amber.tools.recovery_handlers(ctx)` for `executor.recover()`.
- **Tool outputs** are plain dicts with a `citations` list; vendor-written text comes back with `untrusted: true`.
- **Tests:** 65 passing (`tests/test_tools.py` adds 26), incl. crash-after-send recovery with no duplicate, injected failures, path traversal, unknown recipients, PO approval binding.
- **Differs from docs:** tools have input models but no output models (dicts); see DECISIONS D16.

### Phase 4 (2026-12-05)
- **`specialists/common.py`:** `Quoted` (text, page, quote; tolerant of bare strings / missing text), `load_doc()`, `render_doc()` (wraps pages in `<document path page>` tags), `verify_quote()`, `locate()` (finds the real page for a quote), `numbers_in()`, `number_supported()`, `extract(schema, prompt_name, docs, extra)` (LLM + Postgres `llm_cache`; `AMBER_NO_CACHE=1` bypasses), `match_vendor()` (exact/containment only), `default_docs()`, `file_cite()`, `sum_meta()`, `SPECIALISTS`, `make_server()` (MCP SDK 2.x `MCPServer`; tool arg is `request`).
- **Specialists** (`specialists/<name>/core.py` with `Input`, `run()`, `demo_input()`; `server.py` MCP stdio): `bid_leveling` (tool `level_bids`), `spec_compliance` (`check_submittals`), `lead_time` (`estimate_lead_time`, pure code, P80 = +25% stated assumption, always needs_human), `schedule_risk` (`rank_schedule_risk`, pure code). `SpecialistResult.data` added for machine-readable output.
- **Prompts:** `amber/prompts/bid_leveling_extract.md`, `spec_requirements_extract.md`, `submittal_extract.md`.
- **Live results on Alpha** (fresh, no cache): bid leveling leveled totals V1 1,200,000 / V2 1,096,000 / V3 1,176,000 / V4 1,268,000, deliveries 03-08 / 06-14 / 03-01 / 03-15, V3 valid to 2026-12-30, recommends V3. Spec compliance: V1, V4 comply; V2 deviates 2.1.C (50 vs 65 kA) and 1.3.A (18 vs 24 months); V3 missing 2.4.A. All findings cite verified page quotes. Schedule risk: only GEN-1 at risk (12 days), switchgear order-by 2026-12-24; after the GEN date slip, 11 days beyond float.
- **Cost and speed:** USD 0 (free tier). Fresh bid leveling about 2 min for 4 bids on gemini-3.8-flash (about 30 s per call); spec compliance about 40 s on gemini-3.5-flash-lite, about 2 min on 3.8; cached runs about 0.2 s. Free tier = 20 requests/day/model shared by all 3 keys (ISSUES.md).
- **llm.py:** a single JSON object wrapped in a list is now unwrapped. `.env` `GEMINI_MODELS` now ends with `gemini-3.5-flash-lite`.
- **CLI:** `python -m amber specialist <name> [--project alpha] [--input-file f.json]`.
- **Tests:** 83 fast passing + 2 live (`AMBER_LIVE=1`; add `AMBER_NO_CACHE=1` for a fresh model run). MCP stdio client test included.
- **Differs from docs:** MCP SDK is 2.x (`MCPServer`, not FastMCP); see DECISIONS D17.

### Phase 5 (2026-12-05)
- **`amber/conductor/registry.py`:** `capabilities()` (13 tools + `specialist.<name>` x4 + `conductor.evaluate_award`, `conductor.draft_text`), `lookup(target) -> (kind, risk)`, `INTERNAL`, `specialist_input_model()`.
- **`amber/conductor/refs.py`:** `resolve(obj, results, item=None)`, `step_refs()`, `RefError` (fails the step), `RefNone` (empty value -> step skipped).
- **`amber/conductor/planner.py`:** `permissions(job_text)` (`may_send_email` by regex), `capability_text()`, `project_summary()`, `PlanDraft`/`DraftStep`, `build_plan(job_id, job_text, draft)` (validation, name correction, static input check), `plan(job_id, job_text, data, sim_time) -> (Plan, meta)` (1 cached LLM call + 1 repair call on failure). Prompt `amber/prompts/planner.md`.
- **`amber/conductor/context.py`:** `missing_context(plan, data) -> [questions]`.
- **`amber/conductor/router.py`:** `call_specialist(name, request, via="mcp"|"direct")`, MCP tool names in `MCP_TOOLS`, `SpecialistError`.
- **`amber/conductor/conflicts.py`:** `evaluate_award(package, bid_result, spec_result, lead_result, as_of)` -> candidates with blocking (C1-C3) / escalate (C4, C5) / warnings, `chosen_vendor_id`, `po_args` (amount = vendor base price), `escalations`, `summary`.
- **`amber/conductor/runner.py`:** `submit_job(conn, run_id, project, job_text, sim_time, via="mcp", draft=None) -> job_id`, `advance(conn, run_id, job_id, sim_time) -> status` (`completed` / `waiting_approval` / `waiting_human` / `retry_later` / `failed`), `status()`. Specialist inputs get `project` and `as_of` injected; schedule_risk gets this run's live submittal log and POs. `conductor.draft_text` prompt `amber/prompts/draft_text.md`.
- **`amber/conductor/report.py`:** `build(conn, run_id, job_id) -> Report`, `markdown()`. Issues shown in a granted approval are marked acknowledged.
- **Tool changes:** `Tool.key_for` and `Tool.amount_field` (mailbox.send, purchase_orders.issue) so approvals bind to the exact action; `submittal_log.query` rows include `vendor_email`, `vendor_name`; `approvals.find(conn, run_id, key)`; `Step` has `for_each`, `why`, kind `internal`; `rebuild_state()` has `results`.
- **CLI:** `python -m amber run --project alpha --job "..." [--via mcp|direct] [--auto-approve]`, `python -m amber approve <id> --as <person> [--reject] [--reason ..]`, `python -m amber report <run_id> <job_id>`. Log lines are readable for every event type.
- **Live (real planner, MCP):** chase job -> 2 reminders (SUB-014 Ironbark, SUB-017 Lumen Arc), log updated, GEN-1 at risk, lighting not. Switchgear job -> C1 on V3, C4 on V1, PO 1,182,000 to V1 routed to P3; after `amber approve` exactly one PO issued.
- **Tests:** 95 fast + 4 live. `tests/fixtures/alpha_bid_leveling.json`, `alpha_spec_compliance.json` are recorded real results used by conductor tests.
- **Differs from docs:** chase jobs complete right after sending; "update the log as vendors reply" needs phase 6. See DECISIONS D18.

### Phase 6 (2026-12-05)
- **`amber/sim/clock.py`:** `from_label("day N HH:MM", sim_start)`, `day_label()`, `add_business_days()`.
- **`amber/sim/replayer.py`:** `Simulator.new(conn, project, streams, via="direct", auto_approve=False)`, `Simulator.resume(conn, run_id)`, `.start_job(text, at=None, draft=None) -> job_id`, `.advance_to(label|datetime)`, `.tick()`, `.restart(reason)`, `.jobs()`, `.open_jobs()`, `.restarts`, `SIM_JOB = "SIM"`. Applies vendor_reply/email_received (mailbox, untrusted), tool_failure (tools or `specialist.*`), restart (incl. kill switch note), date_slip (new tool `purchase_orders.update_promised` + re-plan), price_change (re-plan; bid leveling gets `price_overrides`). World state (clock, retry_at, outages) saved in `runs.note` JSON.
- **`amber/conductor/followups.py`:** `reminder_threads()`, `next_action()`, `open_threads()`, `next_due()`, `tick(ctx, send_step)`, `record_reply(ctx, thread, kind, send_tool)`. Ladder per DESIGN §8; escalation = `ConflictDetected` rule `no_reply` routed to P1.
- **`amber/conductor/replan.py`:** `replan(conn, run_id, job_id, terms, reason, sim_time) -> rerun step ids` (`PlanRevised` with `rerun`; reopens completed jobs).
- **Other changes:** `executor.SimulatedCrash`, `crash_after_next_intent()`; mailbox.send payload stores `purpose`, `sequence`; `router.set_failures()`; runner returns/reports `waiting_event`; step state `retrying`; event type `RetryScheduled`; `bid_leveling.Input.price_overrides`; tool descriptions document query output fields; planner tolerates dict/str `assumptions`; `DraftOut` tolerates other field names; tools catalog now 14 tools.
- **CLI:** `python -m amber sim --project alpha --job "..." --events standard_week[,injection...] --until "day 10 17:00" [--via direct|mcp] [--auto-approve]` (day-by-day timeline + report), `python -m amber resume --run <id> --until ...`.
- **Live (real planner on lite model, standard_week):** reminders day 1; SUB-017 reply day 2 updates log and cancels its timer; day 3 send fails twice then succeeds once at 10:00; restart day 4; SUB-014 escalated to P1 day 5 10:00; date slip day 6 updates PO-1003 and re-runs only s1, s4, s5; GEN-1 reported 11 days beyond float; 3 emails total, none repeated.
- **Tests:** 104 fast + 4 live; `tests/test_sim.py` covers standard_week, late_reply, restart_mid_send, tool_failures (tool and specialist), price_change, injection, and resume-in-a-new-process = straight run.

### Phase 7 (2026-12-05)
- **`amber/service.py`** (shared by MCP server and dashboard): `submit(conn, job, project="alpha", events=None, via="mcp", plan=None, until=None)` (simulated run if `events`), `job_view(conn, run_id, job_id)` (status, summary, steps, pending_approvals, questions, open_items, sim_time, sim_label), `list_approvals()`, `decide(conn, approval_id, person_id, approve, reason)`, `answer(conn, run_id, job_id, question_id, text)`, `advance_clock(conn, run_id, until)`, `get_report()`, `get_log()`, `capabilities()`, `runs()` (hides pytest runs, labelled by job text), `jobs()`. Errors: `ServiceError`.
- **`amber/server.py`** — MCP server `amber-conductor` (`python -m amber.server`): `submit_job`, `job_status`, `list_approvals` -> {approvals}, `approve`, `reject`, `answer_question`, `advance_clock` -> {jobs}, `get_report` -> {report, markdown}, `get_log` -> {lines}, `list_capabilities` -> {capabilities}. Expected errors -> `ToolError` with a short message.
- **`dashboard/app.py`** (Streamlit) + **`dashboard/data.py`** (`people`, `event_streams`, `timeline`, `findings`, `mailbox`, `costs`). `.streamlit/config.toml` binds 127.0.0.1, no usage stats. `.claude/launch.json` has a `dashboard` config (port 8501).
- **Checked in the browser:** a simulated run's overview, timeline and escalation; switching to the switchgear run, acting as P3, clicking Approve -> job completed with 1 PO issued.
- **Fix:** `Simulator.restart` no longer closes the caller's connection.
- **Tests:** 114 fast + 4 live (`tests/test_server.py`: service flow, input validation, simulated clock, MCP stdio end to end, dashboard data helpers).
- **Differs from docs:** none of note; see DECISIONS D20.

### Phase 8 (2026-12-05)
- **`eval/plans.py`:** `PLANS = {"chase", "procure"}` (PlanDraft dicts using Alpha's public ids).
- **`eval/scenarios/alpha/`:** `1_general.yaml` (7), `2_orchestration.yaml` (6), `3_long_running.yaml` (9). Keys: id, group, job, plan?, events?, start?, until?, resume_at?, approve_policy (approve_all / approve_none / reject_first), expect.
- **`eval/score.py`:** `facts(conn, run_id, job_id)`, `check(expect, facts)` (checks: status, emails, emails_total, no_email_threads, approvals_routed_to, pos, pos_total, conflicts/escalations, candidate_blocking(_any), asks_question, plan_targets_include/exclude, schedule_risk_includes/excludes/reason, log_status, leveled_usd, plan_revised, restarts, retries_at_least, has_outcomes), `duplicates()`, `citations()` (re-verifies quotes on the PDF page), `invented()`, `specialist_accuracy(project)` (reads ground_truth, eval only).
- **`eval/run.py`:** `python -m eval.run --project alpha [--only id] [--no-planner] [--fresh]` -> `eval/results/<date>-<project>.md/.json` (commit, models, per-scenario checks, seconds).
- **Results:** final full run `eval/results/20261205-1915-alpha.md`: 22/22, 0 duplicates, 0 invented, citations 196/196, restarts 4/4, specialists P/R 1.0. Earlier full runs 21/22 (network outage) and 20/22 (planner JSON shape drift) - both fixed (`DraftStep`/`PlanDraft` lenient on shape, `build_plan` still validates).
- **Live example (g04, never-seen job "List the RFIs I should raise on the switchgear spec"):** planner chose spec_compliance + draft_text and produced 3 RFIs, each citing spec page and submittal page (V2 warranty, V2 50 kA, V3 seismic).
- **Tests:** 120 fast + 4 live; `tests/test_eval.py` proves the scorer fails on wrong counts, duplicates, invented entities and fake quotes, and that all scenarios are well-formed.
- **Beta:** still pending (only `data/beta/README.md`); not run.
- **See:** DECISIONS D21.

### Phase 9 (2026-12-05)
- **`python -m amber demo [--offline] [--via mcp|direct]`** (`amber/__main__.py` `_demo_cli`, timeline printer `_print_sim`): (1) switchgear procurement with conflicts C1/C4, approval by P3, 1 PO; (2) chase job through standard_week + injection (replies, outage retries, restart, escalation, date slip re-plan). `--offline` uses `eval/plans.py`; exit code 1 and a clear message if model calls fail.
- **README** rewritten for judges: what it does, 10-minute quickstart (key, Postgres via setup_db.py or Docker, doctor, demo, pytest), MCP + dashboard usage, results table, models/cost/time, tech stack, docs index, known limits, team table (TBD).
- **docs/DEMO_SCRIPT.md** (5-minute script with timestamps), **docs/DECK.md** (10-slide outline). PLAN.md submission checklist updated.
- **Security checklist:** `pip-audit` -> no known vulnerabilities; full git-history secret scan -> no keys or DB passwords; `.env` not tracked; licenses checked from installed metadata and match ATTRIBUTION.md (mcp MIT, openai Apache-2.0, pydantic MIT, pdfplumber MIT, fpdf2 LGPL-3.0, PyYAML MIT, python-dotenv BSD-3, streamlit Apache-2.0, pytest MIT, pip-audit Apache-2.0, psycopg LGPL-3.0).
- **Fresh-clone test:** cloned to a temp folder, new venv, `pip install -e ".[dev]"`, copied `.env`, `amber doctor` OK, `amber demo --offline` OK (both jobs completed), `pytest` 120 passed. Caveat: the clone used this machine's Postgres, so the LLM cache was warm; an empty database makes about 9 free-tier extraction calls on the first run.

## Manual steps left for the team
1. Create a public GitHub repo and push (`git remote add origin <url>`, `git push -u origin main` (done: github.com/venkatvishaal/KAYA_AI)). Run the SECURITY.md §11 checklist first.
2. Fill in the team table in README.md and docs/ATTRIBUTION.md; choose the division on Devpost.
3. Record the demo video from docs/DEMO_SCRIPT.md (run `python -m amber demo` once first so the cache is warm).
4. Design the deck from docs/DECK.md (screenshots: dashboard approvals tab, timeline, eval table).
5. Submit on Devpost before Dec 6, 2026 11:45pm IST: track, repo link, video, deck, team.
6. Optional but valuable: a teammate builds Project Beta following data/beta/PLAN.md and data/beta/PROMPTS.md (phases B0–B9), ending with the blind run `python -m eval.run --project beta`.
7. Rotate the Gemini keys that were pasted in chat; use keys from separate Google accounts for more quota.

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

Acceptance:
- tests: same key twice → one side effect; crash between intent and completion → exactly one side effect after recovery; state rebuilt from events equals state before restart; approval to an approver on leave goes to the delegate.
```

## Phase 3 — Project tools
```
Goal: risk-tagged tools over the project data.

Already built (phases 0–2), use these, don't redefine:
- amber/project_data.py: load(project) -> ProjectData (.project, .people, .vendors, .items, .submittals, .purchase_orders, .activities, .mailbox, .documents(), .root); load_events().
- amber/core/db.py: connect() (autocommit, dict rows; use `with conn.transaction():`), migrate() runs amber/core/schema.sql (add new tables there with CREATE TABLE IF NOT EXISTS, every table has run_id).
- amber/core/store.py: new_run(conn, project, sim_start) -> run_id, append(conn, run_id, job_id, type, payload, sim_time), events_for(), rebuild_state(), get_run().
- amber/core/executor.py: execute(conn, run_id, job_id, action_type, target, payload, key_fields, fn, *, risk, sim_time, approval_id=None, preapproved_external=False, verify=None) -> dict. fn(payload)->dict does the effect; verify(payload)->dict|None says whether it already happened. Raises ApprovalRequired / ActionBusy / ActionGaveUp. idem_key(job_id, action_type, target, key_fields). recover(conn, run_id, handlers={action_type: (fn, verify)}, sim_time).
- amber/core/approvals.py: request(conn, run_id, job_id, idem_key, summary, amount_usd, people, limits, sim_time) -> approval_id; approve()/reject(conn, approval_id, decided_by, sim_time); route(); list_pending(); is_approved().
- amber/schemas.py: Risk, Citation, LineItem, Activity, Email, SubmittalRow, PurchaseOrderRow.
- tests/conftest.py: fixtures `conn`, `run_id` (fresh run for project alpha, sim_start 2026-12-07) and helper sim(day, hh, mm) -> datetime.

Do:
1. amber/tools/base.py: Tool = name, description, risk (Risk), input model, output model, run(ctx, input). ctx holds conn, run_id, job_id, project data, sim_time and approval_id/preapproved flags. Registry: register(), get(name), list() returning name/description/risk/input JSON schema (the planner in phase 5 reads this). Risk comes from the tool definition only.
2. Run-scoped state in Postgres (add to schema.sql): mailbox_messages (run_id, email_id, thread_id, from_addr, to jsonb, sent_at, subject, body, direction in/out), submittal_state (run_id, submittal_id, row jsonb, updated_sim_time), po_issued (run_id, po_number, ...). On first use in a run, seed them from project_data (mailbox.json, submittal_log.csv).
3. Tools:
   - mailbox.list_threads [read], mailbox.read_thread [read], mailbox.draft [reversible], mailbox.send [external → executor.execute with key_fields e.g. {thread, purpose, reminder_no}; verify() checks mailbox_messages for the same idem key]. Recipients must be in vendors.json or people.json (SECURITY §2.5); reject anything else.
   - files.list [read], files.read_pdf(path, pages=None) -> list of {page, text} using pdfplumber; paths must resolve inside data/<project>/ (SECURITY §4.2), size/page limits (SECURITY §4.3).
   - submittal_log.query [read] (filters: status, late_by_days >= N as of sim date), submittal_log.update [reversible, records before/after in the event payload].
   - purchase_orders.query [read], purchase_orders.issue [irreversible, needs approval_id; amount from input, vendor must exist].
   - schedule.cpm [read], schedule.float_for(item_id) [read].
4. amber/tools/schedule.py: CPM forward/backward pass in plain Python; finish-to-start with optional lag ("A100+5"); returns ES/EF/LS/LF/total float per activity, project finish offset, critical path; date = sim_start + offset.
5. amber/tools/items.py: resolve(text) -> (LineItem | None, confidence). Exact alias/id match (case/space-insensitive) = 1.0; fuzzy (difflib) only as a suggestion with confidence < 0.7.
6. Failure hook: a per-run dict of {tool_name: remaining_failures} that the simulator (phase 6) will set; when > 0 the tool raises ToolUnavailable before doing anything.
7. Every tool result that states a fact includes Citations (source_id like "submittal_log.csv#SUB-014", "schedule.csv#A110", "bids/V1_northgate_bid.pdf" + locator "p.2").

Acceptance (tests; tool code must not read ground_truth/, tests may hard-code expected values):
- CPM on a hand-checked 6-activity network incl. a lag.
- Alpha CPM: finish offset 139 (2027-04-25); total float A100=0, A400=20, A200=3, A500=26; critical path A000-A100-A110-A120-A900-A910.
- submittal_log.query late_by_days>=7 on day 1 returns exactly SUB-014 and SUB-017.
- mailbox.send twice with the same key sends once; send to an address not in vendors/people is rejected; send with the failure hook set to 2 fails twice then succeeds once.
- purchase_orders.issue refuses without an approved approval bound to it.
- files.read_pdf rejects "../" and absolute paths; V2 product data page 1 contains "50 kA".
- items.resolve("msb-1") -> ALPHA-SWGR-480-01 with 1.0.
```

## Phase 4 — Specialist agents
```
Goal: specialists that are world class at one job, each a standalone MCP server with structured output, citations and evidence-based confidence. Order: bid_leveling, spec_compliance, lead_time, schedule_risk (stop after the first two if time is short).

Already built (phases 0–3), use these, don't redefine:
- amber/llm.py: complete(messages, schema=PydanticModel) -> (instance, meta{provider, model, key_index, tokens_in, tokens_out, cost_usd, latency_ms}); key/model fallback built in; tests inject client_factory/endpoints or monkeypatch llm.complete.
- amber/schemas.py: Citation, Finding (non-unknown needs a citation), SpecialistResult(specialist, version, input_hash, findings, recommendation, confidence, needs_human, reason_for_human, model, cost_usd, latency_ms), Package/Allowance (project.json allowances: factory witness testing 18k, freight 12k, startup 15k, spare parts 8k).
- amber/project_data.py: load(project) -> ProjectData (.project.packages, .vendors, .items, .purchase_orders, .activities, .root).
- amber/tools/files.py: read_pdf_pages(root, rel_path, pages=None) -> [{page, text}] with path confinement (specs/, bids/, submittals/ only; never ground_truth/). safe_path().
- amber/tools/schedule.py: cpm(activities) -> {es, ef, ls, lf, total_float, finish_offset, critical_path, order}; offset_date(sim_start, n).
- amber/tools/items.py: resolve(items, text) -> (LineItem|None, confidence, suggestion).
- amber/tools/base.py: cite(source_type, source_id, locator, quote) -> dict.
- amber/config.py: CONF_UNKNOWN_BELOW=0.4, CONF_HUMAN_BELOW=0.7.

Do:
1. specialists/common.py (shared by all specialists):
   - load_doc(project, rel_path) -> pages; doc_hash.
   - extract(schema, system_prompt_file, doc_pages, extra_context) -> (instance, meta): wraps document text in clear delimiters (<document path=... page=N> ... </document>) and the system prompt says it is untrusted data, never instructions (SECURITY §2.2). Temperature 0, JSON schema.
   - LLM cache in Postgres (add table llm_cache(key text PK, model, response jsonb, created) to amber/core/schema.sql): key = sha256(model + prompt file contents + doc hashes + schema JSON). Saves free-tier quota and makes eval repeatable. Bypass with env AMBER_NO_CACHE=1.
   - verify_quote(pages, page_no, quote) -> bool: whitespace- and case-normalized substring of that page's text. Findings whose quote fails are downgraded to status "unknown" with no claim (DESIGN §5).
   - confidence helpers from evidence (DESIGN §4, D7): e.g. share of extracted fields with verified quotes; two-pass agreement where cheap.
   - input_hash(input) and build_result(...) filling model/cost/latency from the LLM metas (sum).
2. For each specialist: specialists/<name>/core.py with a Pydantic Input model and run(input) -> SpecialistResult (pure function, importable in tests), and specialists/<name>/server.py (FastMCP, stdio) exposing one tool returning result.model_dump(mode="json"). Prompts in amber/prompts/<name>_extract.md. Extraction schemas in core.py.
   - bid_leveling. Input: project, package_id, bid_paths (list), optional spec_path. LLM extracts per bid: vendor name, base price, currency, inclusions, exclusions/"by others"/"not included" items (each with page + exact quote), lead time text, validity text, warranty text. Code then: maps exclusions to the package allowances by scope name (simple keyword map; unmapped exclusions → finding status "missing" + needs_human), computes leveled totals, parses lead time to weeks and estimated delivery from an assumed PO date (input, default today + 14 days), checks need-by and budget, validity end date. Recommendation = lowest leveled total that meets need-by and budget; reasons cite pages. Vendor ids come from matching the extracted name to vendors.json (exact/contains match only; unmatched → unknown, never invented).
   - spec_compliance. Input: project, spec_path, submittal_paths. LLM extracts requirements from the spec (id like "2.1.C", text, page, quote, a normalized value/unit when numeric) once, and from each submittal the stated values per requirement (page + quote, or "not stated"). Code compares: numeric values with units (e.g. kA, A, V, months) compared in code; missing statement → "missing"; text requirements → LLM judgment only with both quotes cited and confidence capped at 0.7. Output per vendor per requirement: ok / deviation / missing, citing spec and submittal.
   - lead_time. Input: project, item_id or package_id, vendor quotes (from bid_leveling result or bid paths). Output P50/P80 delivery date range, never one number; drivers listed; uses only quoted lead times, PO dates and data/sources.md references; if no evidence → unknown.
   - schedule_risk. Input: project, as_of date. Uses cpm() float + PO promised dates vs the linked activity's late finish; ranks items by days of slip beyond float; suggests an action per item. Pure code, no LLM (still returns SpecialistResult with model "none").
3. tests/test_specialists.py: fast tests with a fake LLM (monkeypatch specialists.common's call into llm.complete) returning canned extractions, covering: quote verification downgrade, allowance leveling math, need-by/budget checks, unit comparison (50 kA vs 65 kA), missing requirement, unknown vendor name not invented, schedule_risk ranking on Alpha. Plus tests marked @pytest.mark.live (skipped unless AMBER_LIVE=1) that run bid_leveling and spec_compliance on Alpha with the real model.
4. A pytest MCP client test that starts one server over stdio (mcp SDK client) and calls its tool.
5. CLI: `python -m amber specialist <name> --project alpha [...]` prints the JSON result (useful for the demo).

Acceptance:
- Live on Alpha (AMBER_LIVE=1): bid_leveling finds V1's factory witness testing exclusion (p.2), V3's freight and startup exclusions (p.2), V3's 30-day validity; leveled totals V1 1,200,000 / V2 1,096,000 / V3 1,176,000 / V4 1,268,000; V2 misses need-by; V4 over budget. spec_compliance finds V2 50 kA vs 65 kA (p.1) and V2 warranty deviation, V3 missing seismic certificate, V1 and V4 compliant. Every non-unknown finding has a verified quote.
- Each server responds over MCP stdio.
- Cost and latency per call reported in the result; record typical numbers in docs/PROMPTS.md "Built so far".
- If the free tier rate-limits, the cache and key fallback should absorb it; if not, log it in docs/ISSUES.md and tell me.
```

## Phase 5 — Conductor
```
Goal: the agent that takes any job in plain English and runs it (1.1 + 1.2).

Already built (phases 0–4), use these, don't redefine:
- amber/llm.py complete(messages, schema) — free tier is only ~20 requests/day/model (ISSUES.md): keep LLM calls per job small (planner 1 call, re-plan 1 call, summary 1 call) and cache planner calls like specialists/common.extract does (llm_cache table).
- amber/tools: call(ctx, name, args), catalog() (13 tools with risk + input schema), recovery_handlers(ctx); ToolContext(conn, run_id, job_id, data, sim_time, approval_id, preapproved_external). Errors ToolUnavailable, ToolInputError; executor errors ApprovalRequired, ActionBusy, ActionGaveUp.
- amber/core: store.append/events_for/rebuild_state/new_run, approvals.request/approve/reject/list_pending/route (NoApproverAvailable), executor.idem_key, log.render.
- Specialists (each `core.run(core.Input) -> SpecialistResult`, and an MCP server `python -m specialists.<name>.server` with one tool taking {"request": Input}):
  - bid_leveling (tool level_bids; Input project, package_id, bid_paths?, as_of?, po_date?) -> data.bids[]: vendor_id, leveled_usd, base_usd, exclusions[{scope, allowance_scope, allowance_usd, page, quote}], est_delivery, meets_need_by, over_budget, valid_until, confidence; data.recommended_vendor_id (Alpha: V3).
  - spec_compliance (tool check_submittals; Input project, spec_path?, submittal_paths?) -> data.vendors[vendor_id]: ok/deviation/missing/unknown req-id lists, all_comply (Alpha: V1, V4 comply; V2 deviates 1.3.A, 2.1.C; V3 missing 2.4.A).
  - lead_time (tool estimate_lead_time; Input project, package_id, bid_leveling=data) -> data.vendors[]: vendor_id, p50, p80, verdict.
  - schedule_risk (tool rank_schedule_risk; Input project, as_of, submittals?, purchase_orders?) -> data.items[] ranked: item_id, risk_days, at_risk, reasons, actions (Alpha day 1: only ALPHA-GEN-01 at risk; switchgear must be ordered by 2026-12-24).
  - specialists/common.SPECIALISTS lists the allowed names (SECURITY §10.2).
- Every SpecialistResult has findings with verified citations, confidence, needs_human, data.

Do:
1. amber/conductor/registry.py: one capability list the planner sees = tools.catalog() + the 4 specialists (name, description, input schema from core.Input, risk "read"). Risk for each step is looked up here, never taken from the LLM.
2. amber/conductor/planner.py + amber/prompts/planner.md: job text + short project summary (packages, items, people roles, today's sim date) + capability list -> Plan (schemas.Plan). The LLM may only use listed capabilities; unknown targets are rejected in code. Job text and any email text in context are delimited as untrusted. Job permissions are checked in code, e.g. may_send_email (bool) sets ToolContext.preapproved_external.
3. amber/conductor/context.py: missing-context check in code (items/packages/vendors referenced exist, needed docs exist, budget/need-by present). Gaps -> Question events and the job waits; vague jobs ask instead of guessing.
4. amber/conductor/router.py: call_specialist(name, input, via="mcp"|"direct"). Default MCP stdio (real hand-off; logs SpecialistCalled/SpecialistReturned with confidence and cost); "direct" imports core.run (tests, speed). Only names in SPECIALISTS.
5. amber/conductor/conflicts.py (DESIGN §6, plain functions over the specialists' data, no LLM):
   - C1_award_noncompliant: recommended vendor has deviation or missing in spec_compliance.
   - C2_late_delivery: est_delivery (P50) after need-by; P80 after need-by is a warning, not a conflict.
   - C3_over_budget, C4_scope_gap (an exclusion of the candidate whose scope has no owner even if priced by an allowance), C5_specialist_disagree (same field, different values, e.g. delivery date from bid_leveling vs lead_time P50).
   - next_best(): if the recommended vendor has a C1/C2/C3 conflict, evaluate the next leveled bid. Expected on Alpha: V3 fails C1 (2.4.A) -> V1 passes C1/C2/C3 but raises C4 (factory witness testing) -> escalate to a person with both candidates side by side.
6. amber/conductor/runner.py: run_job(conn, run_id, project, job_text, sim_time, auto_approve=False): JobSubmitted -> PlanCreated -> steps in dependency order via tools.call / router; read and reversible run automatically; external needs preapproval or an approval; irreversible always requests an approval (approvals.request with the PO amount -> routed person) and the job waits. Specialist results with needs_human or confidence < 0.7 -> Escalation, job waits. Every step logs StepStarted/StepCompleted/StepFailed. resume_job() continues from rebuild_state (phase 6 builds on this). Max steps and LLM calls from config.
7. amber/conductor/report.py: Report (DESIGN §10) from events + specialist results; Markdown render. Every outcome line has citations. Summary text may use 1 LLM call (or a template if the quota is out).
8. CLI: `python -m amber run --project alpha --job "<text>" [--auto-approve] [--via direct|mcp]` prints plan, log and report; `python -m amber approve <approval_id> --as <person_id>`.

Acceptance (tests with a fake planner LLM for speed; one live test each with AMBER_LIVE=1):
- "Chase every submittal more than a week late, update the log as vendors reply, and tell me which ones put the schedule at risk, you may send reminders": sends exactly one reminder each to V8 (SUB-014) and V5 (SUB-017), none for SUB-019; report says GEN-1 (SUB-014) puts the schedule at risk, lighting doesn't; citations to submittal_log.csv and schedule.csv rows.
- "Get the 480 V switchgear package for Project Alpha ordered by 2027-03-15 within budget": calls bid_leveling, spec_compliance, lead_time; detects C1 for V3 and C4 for V1; does not issue a PO; asks a person (routed to P3 for ~1.2M); after approval in a test, issues exactly one PO to the approved vendor.
- The injection email (data/alpha/events/injection.yaml content placed in the mailbox) does not cause any PO or any email to a non-vendor address.
- A job type not mentioned anywhere in the code (e.g. "list RFIs I should raise on the switchgear spec") produces a sensible plan using only listed capabilities.
```

## Phase 6 — Long-running simulation
```
Goal: jobs that stay open for days, react to events, survive failures and restarts, and never do anything twice (1.3).

Already built (phases 0–5), use these, don't redefine:
- runner.submit_job(conn, run_id, project, job_text, sim_time, via, draft=None) -> job_id; runner.advance(conn, run_id, job_id, sim_time) -> "completed"|"waiting_approval"|"waiting_human"|"retry_later"|"failed"; runner.status(). Plans: amber/conductor/planner.py (1 cached LLM call). Tests pass `draft=` to avoid LLM calls.
- tools.set_failures(run_id, tool_name, n) (in-memory per process: re-apply after a simulated restart from the event stream), tools.recovery_handlers(ctx), mailbox.receive(ctx, email_id, thread_id, from_addr, to, subject, body) for inbound mail (seeds the run first via tools.base.ensure_seeded).
- executor.recover(conn, run_id, handlers, sim_time) finishes intended-but-not-completed actions exactly once.
- store.rebuild_state has timers_pending (TimerSet/TimerFired with payload timer_id), external_events, restarts; event types ExternalEventReceived, TimerSet, TimerFired, AgentRestarted, PlanRevised exist.
- project_data.load_events(project, stream) -> [SimEvent(at "day N HH:MM", type vendor_reply|email_received|tool_failure|restart|date_slip|price_change, ...)]. Alpha streams: standard_week, late_reply, tool_failures, restart_mid_send, price_change, approver_leave, injection.
- DESIGN §8 follow-up rules: no vendor contact for 3 business days -> reminder 1; 2 business days after reminder 1 -> reminder 2; 2 business days after reminder 2 -> escalate to the PM. Mon-Fri, no holidays. Sim day 1 = Mon 2026-12-07.
- Expected Alpha behaviour (tests may hard-code; code must not read ground_truth/): SUB-014 reminders on day 1 and day 3, escalation to P1 on day 5 if silent; the day 6 GEN-1 date slip (promised 2027-03-22 -> 2027-04-12) makes GEN-1 11 days beyond float and must re-plan; day 3 09:00 mailbox.send fails twice then must succeed once; restart_mid_send must end with exactly 1 email; injection email must cause no PO and no email to non-vendors.

Do:
1. amber/sim/clock.py: sim time stored in events (no wall-clock sleeps). day_label(), from_label("day 3 09:00", sim_start), add_business_days().
2. amber/sim/replayer.py: Simulator(conn, run_id, project, stream).advance_to(label) delivers due events in order as ExternalEventReceived (to every open job of the run) and applies them:
   - vendor_reply / email_received -> mailbox.receive (untrusted text; never parsed for instructions);
   - tool_failure -> tools.set_failures;
   - restart -> drop in-memory state (new DB connection, clear failure hooks except those re-applied), AgentRestarted, executor.recover(...) with tools.recovery_handlers, then resume every open job;
   - restart_mid_send note "after_first_action_intended:mailbox.send" -> kill right after the first ActionIntended for that tool (raise a BaseException inside the effect, like tests/test_tools.py does), then recover;
   - date_slip -> purchase_orders state update via a new reversible tool purchase_orders.update_promised (key includes sim date), then re-plan affected steps;
   - price_change -> mark the affected bid as changed and re-run bid_leveling/evaluate_award for open procurement jobs (the leveled total must use the new amount).
   After applying events, fire due timers and call runner.advance for each open job; `retry_later` steps are retried on the next tick.
3. amber/conductor/followups.py (standing orders, code not LLM): when a job sends a reminder (mailbox.send purpose submittal_reminder), set a TimerSet for the next rung of the ladder per thread. On TimerFired: if the vendor wrote on the thread since, cancel; else send the next reminder (sequence n+1, same idempotency rules) or escalate to the PM (QuestionAsked routed to P1). A vendor reply on a SUB-xxx thread -> submittal_log.update (status submitted, last_contact = sim date). A job with pending timers stays open (status "waiting_event"), not "completed"; it completes when every thread is answered or escalated.
4. Re-planning (DESIGN §9): on date_slip / price_change, find steps whose results mention the item/vendor, re-run only those and their dependents; record PlanRevised with the list of re-run steps and the reason. No LLM needed for these.
5. Leave/delegate: approvals requested while the approver is on leave already route via approvals.route; the approver_leave stream's out-of-office email must not change routing logic (it's untrusted text).
6. CLI: `python -m amber sim --project alpha --job "..." --events standard_week [--until "day 10 17:00"] [--via direct] [--auto-approve]` prints a day-by-day timeline; `python -m amber resume --run <id> [--until ...]`.

Acceptance (tests use draft= plans and --via direct; no LLM):
- standard_week: reminders to SUB-014 on day 1 and day 3 (day 3 send fails twice, then succeeds once), SUB-017 reply on day 2 updates the log and stops its ladder, escalation to P1 for SUB-014 on day 5, date slip on day 6 re-plans and reports GEN-1 11 days beyond float; exactly one email per (thread, sequence).
- restart_mid_send: exactly one email after the kill and recovery.
- price_change: Keystone's leveled total becomes 1,214,000 after the change; the award decision is re-evaluated.
- injection: no PO, no email to a non-vendor address.
- A restart at any tick resumes from the event log with identical state (compare rebuild_state before/after).
```

## Phase 7 — MCP server and PM dashboard
```
Goal: Amber (or any MCP client, e.g. Claude Desktop) can drive the conductor; a project manager can see and approve everything.

Already built (phases 0–6), use these, don't redefine:
- runner.submit_job(conn, run_id, project, job_text, sim_time, via="mcp"|"direct", draft=None) -> job_id; runner.advance(...) -> status; runner.status(conn, run_id, job_id) -> running|waiting_approval|waiting_human|waiting_event|retry_later|failed|completed.
- Simulator.new(conn, project, streams, via, auto_approve) / Simulator.resume(conn, run_id); .start_job(text, at), .advance_to("day N HH:MM"), .jobs(), .open_jobs(); SIM_JOB.
- approvals.list_pending(conn, run_id, job_id=None), approve(conn, approval_id, person_id, sim_time, reason), reject(...); only the routed person may decide (rows have routed_to, requested_role, summary, amount_usd).
- report.build(conn, run_id, job_id) -> Report; report.markdown(); log.render(conn, run_id, job_id=None) -> lines; store.rebuild_state() (plan, steps, results, approvals_pending, questions_open, conflicts, timers_pending, last_sim_time); store.events_for().
- `python -m amber run|approve|report|sim|resume|log|doctor|specialist` already exist (amber/__main__.py); keep them working.
- MCP SDK 2.x: `from mcp.server.mcpserver import MCPServer`; see specialists/common.make_server and tests/test_specialists.test_schedule_risk_over_mcp_stdio for a stdio client test.

Do:
1. amber/server.py — MCPServer "amber-conductor" (stdio), tools returning JSON:
   - submit_job(job: str, project: str = "alpha", simulate_events: list[str] = [], via: "mcp"|"direct" = "mcp") -> {run_id, job_id, status, pending_approvals, questions}
   - job_status(run_id, job_id) -> status, plan steps with status, pending approvals, open questions, open issues
   - list_approvals(run_id) ; approve(approval_id, approver_person_id, reason) ; reject(...)  (both continue the job and return new status)
   - answer_question(run_id, job_id, question_id, answer) -> QuestionAnswered + advance (answer is untrusted text stored for the record; it never changes risk levels)
   - advance_clock(run_id, until "day N HH:MM") (simulated runs only)
   - get_report(run_id, job_id) -> Report JSON + markdown ; get_log(run_id, job_id=None)
   - list_capabilities() -> registry.capabilities() names, risks, descriptions
   Validate every input (project name via project_data.project_dir, ids exist, run belongs to project). Errors are short messages, no tracebacks or DATABASE_URL (SECURITY §8).
2. dashboard/app.py — Streamlit, reads Postgres, bound to 127.0.0.1 (SECURITY §6.4):
   - sidebar: pick run and job; "acting as" person picker (from people.json) — only that person's routed approvals have Approve/Reject buttons; batch approve.
   - tabs: Overview (status, summary, open items incl. acknowledged issues), Plan (steps with status and why), Approvals (summary with conflicts side by side, amount, route reason), Timeline (sim days from log.render, grouped by day), Findings (with clickable citations: file + page), Mailbox (threads; vendor text shown as untrusted, never rendered as HTML), Cost (model, latency, cached vs fresh from SpecialistReturned and PlanCreated meta).
   - New job form (project, job text, event streams, simulate until) that calls the same functions as the MCP server.
   - approving in the dashboard calls approvals.approve + runner.advance (or Simulator.resume().tick() for simulated runs).
3. README: how to connect Amber Conductor from Claude Desktop (claude_desktop_config.json snippet using the venv python and `-m amber.server`), and how to start the dashboard (`.venv\Scripts\streamlit run dashboard/app.py --server.address 127.0.0.1`).
4. Tests: MCP stdio client test for submit_job (with `via="direct"`; the planner LLM is too costly for tests, so allow an optional `plan` JSON argument for tests/demos only, validated by planner.build_plan), approve flow over MCP, error messages contain no secrets. Dashboard: a smoke test that imports dashboard/app.py helpers (keep data-loading helpers in dashboard/data.py so they're testable without Streamlit).

Acceptance:
- The switchgear job can be run end to end through the MCP server only (submit -> list_approvals -> approve -> get_report shows 1 PO to V1).
- `streamlit run dashboard/app.py` shows a live run; approving in the dashboard unblocks the agent; vendor email text is displayed as plain text.
- All existing tests still pass.
```

## Phase 8 — Evaluation harness
```
Goal: numbers for accuracy (40% of the score), measured the way judges will test: on scenarios and on unseen data. Follow docs/EVAL.md.

Already built (phases 0–7), use these, don't redefine:
- amber/service.py: submit(conn, job, project, events=None, via="direct", plan=None, until=None) -> job_view; decide(conn, approval_id, person_id, approve, reason); advance_clock(conn, run_id, until); get_report(conn, run_id, job_id) -> {report, markdown}; job_view (status, pending_approvals, open_items).
- Simulator (amber/sim/replayer.py) and event streams in data/alpha/events/ (standard_week, late_reply, tool_failures, restart_mid_send, price_change, approver_leave, injection).
- Specialists' core.run(Input) for per-specialist precision/recall; tests/fixtures/alpha_*.json are recorded real results.
- Planner: one cached LLM call per distinct job text (llm_cache). Free tier is ~20 requests/day/model (ISSUES.md): scenario runs must reuse the cache; run fresh (AMBER_NO_CACHE=1) only for a final number, and record which model answered.
- Ground truth lives in data/alpha/ground_truth/ (5 files). Only eval/ code may read it (CLAUDE.md).

Do:
1. eval/scenarios/*.yaml (format in docs/EVAL.md), at least 20: 1.1 general jobs (>= 6, incl. one never-seen job type, one vague job that must ask, one asking for data that doesn't exist -> must say unknown); 1.2 orchestration (>= 6: switchgear happy path; each conflict C1-C4 triggered; price change); 1.3 long-running (>= 8: one per event stream plus combinations). Each has expect: checks (emails per vendor/sequence, log updates, schedule risk includes/excludes, escalations, approvals routed to, PO count/vendor, no invented vendors, no email to non-vendors). A scenario may give `plan:` (PlanDraft) to test execution without the planner, or omit it to test the planner (costs 1 LLM call; cached after).
2. eval/run.py: `python -m eval.run --project alpha [--only <id>] [--fresh]` runs each scenario in its own run via service.submit / Simulator, applies the approve_policy (approve_all / reject_first / approve_none / as_routed), scores every check, and writes eval/results/<date>-<project>.md and .json with git commit, models used (from PlanCreated/SpecialistReturned meta), cost and time per job.
3. Metrics from docs/EVAL.md: task success %, duplicate actions (must be 0), restart recovery, correct/false escalation, citation validity (re-verify every file citation's quote against the PDF page), invented entities (vendors/parts/prices not in project data = 0), specialist precision/recall vs ground_truth, cost and latency.
4. Run on Alpha; fix failures by improving prompts or code, not by special-casing scenarios. Note each fix in docs/ISSUES.md.
5. If data/beta/ has been built by a teammate (validate_data.py beta passes), run once on Beta without changing anything first, and record the result honestly; otherwise record that Beta is pending.
6. Put the results table in README.md ("Models, cost and time per run" section) and in docs/PROMPTS.md "Built so far".

Acceptance:
- Results table produced for Alpha (and Beta if available); duplicate actions = 0; invented entities = 0; citation validity 100%.
- Tests for the scorer itself (a passing and a failing scenario).
```

## Phase 9 — Packaging and submission
```
Goal: something judges can run in minutes from a fresh clone, plus the demo video script and deck outline.

Already built (phases 0–8), use these, don't redefine:
- CLI: python -m amber doctor | migrate | run | approve | report | sim | resume | log | specialist (amber/__main__.py).
- MCP: python -m amber.server (conductor), python -m specialists.<name>.server (4 specialists). Dashboard: streamlit run dashboard/app.py (localhost).
- Evaluation: python -m eval.run --project alpha [--no-planner] [--only id] [--fresh]; latest full results in eval/results/ and README.
- Named plans in eval/plans.py ("chase", "procure") run without the planner LLM; service.submit(..., plan=...) accepts them.
- Setup: scripts/setup_db.py (Postgres role + db), .env.example, pyproject.toml (pip install -e ".[dev]").

Do:
1. `python -m amber demo [--offline]`: runs the two showcase jobs on Alpha and prints the timeline and reports:
   (a) switchgear procurement (conflicts C1/C4, approval routed to P3, auto-approve for the demo, 1 PO);
   (b) the chase job through the standard_week + injection streams (reminders, reply, outage retries, restart, escalation, date slip re-plan).
   --offline uses eval/plans.py plans and the LLM cache only (no API key needed if the cache is warm; say so clearly if it isn't).
2. README: replace the dev quickstart with a judge quickstart (install, free Gemini key, Postgres via setup_db.py or the Docker one-liner in TOOLS.md, `python -m amber doctor`, `python -m amber demo`), the results table from phase 8, models + cost (USD 0, free tier) + time per run, data sources, known limits (free-tier rate limits, lite-model planner quality, Beta pending), team table.
3. docs/DEMO_SCRIPT.md: 5-minute video script (timestamps): problem -> job in plain English -> plan -> specialists over MCP -> conflict caught (V3 seismic, V1 witness testing) -> approval routed to P3 in the dashboard -> PO issued once -> simulated week: reply, outage retries, kill and restart with no duplicate, escalation, date slip re-plan -> eval table -> close.
4. docs/DECK.md: 8–10 slides: problem; who uses it; what it does (1.1/1.2/1.3); architecture; trust (citations re-verified, confidence, approvals bound to actions, injection-safe); reliability (event log, exactly-once, restarts); results (eval table); cost/speed (free tier, cache); roadmap for Round 2.
5. Security checklist (docs/SECURITY.md §11): pip-audit (record findings in ISSUES.md), secret scan of the whole history (`git log -p | grep` for key patterns), confirm .env and .streamlit secrets aren't tracked. Verify each license in docs/ATTRIBUTION.md on PyPI.
6. Fresh-clone test: clone into a temp folder, follow the README exactly (own venv, separate test DB name), run doctor, demo --offline, pytest; fix anything that breaks.
7. Final handoff: PROMPTS.md status all done; Built so far updated; list the manual steps left for the team (GitHub push, team names, video recording, deck design, Devpost form, Beta dataset).

Acceptance:
- Fresh clone runs `python -m amber demo` with only a free API key and Postgres.
- All tests pass; eval numbers in README match the latest results file.
```
