# Design Decisions

One entry per decision that shapes the build. Add new entries at the bottom; don't edit old ones. To change a decision, add a new entry that says which one it replaces.

Format: **Context** (why we had to decide) · **Decision** · **Alternatives** · **Consequences**.

---

### D1 — Track 01, challenges 1.1 + 1.2 + 1.3 together (2026-12-05)
- **Context:** We need the best chance of winning. Track 01 is the event's headline, and Kaya's Resources page asks the 1.1, 1.2 and 1.3 questions directly.
- **Decision:** One agent covering all three: plans any job (1.1), orchestrates specialists (1.2), runs for days (1.3).
- **Alternatives:** Track 03 (likely crowded, easier to stand out in Track 01); Track 02 (needs vision and audio, hard to prove accuracy).
- **Consequences:** Larger scope. Mitigated by the cut-down plan in PLAN.md.

### D2 — Free-tier tools only (2026-12-05)
- **Context:** Team requirement; Kaya provides no credits.
- **Decision:** Gemini free tier, Groq free tier, Ollama local; all open-source libraries.
- **Alternatives:** Paid APIs (faster, higher limits).
- **Consequences:** Rate limits are the main risk. The LLM client retries and falls back between providers. Failures go in ISSUES.md.

### D3 — One OpenAI-compatible client for all providers (2026-12-05)
- **Context:** Need to switch providers when a free tier runs out.
- **Decision:** Use the `openai` Python client with a per-provider base URL.
- **Alternatives:** Each provider's own SDK; LiteLLM.
- **Consequences:** Switching is a `.env` change. Provider-specific features (e.g. Gemini file upload) aren't used.

### D4 — No agent framework (2026-12-05)
- **Context:** Judges reward going "deeper than an API call"; frameworks hide the loop and add weight.
- **Decision:** Plain Python loop: plan → check context → route → run → check conflicts → re-plan.
- **Alternatives:** LangChain, LangGraph, CrewAI.
- **Consequences:** We write durability and logging ourselves, which is also what we want to show.

### D5 — SQLite append-only event log for durable state (2026-12-05)
- **Context:** 1.3 needs restart recovery and no duplicate actions.
- **Decision:** All state is rebuilt from an append-only `events` table; side effects go through an idempotent executor (outbox pattern).
- **Alternatives:** Temporal (needs a server), LangGraph checkpointer, JSON files.
- **Consequences:** Free and inspectable. Single writer only; fine for a demo, would move to Postgres or Temporal at Kaya's scale.

### D6 — Deterministic checks in code, LLM for language only (2026-12-05)
- **Context:** Accuracy is 40% of the score, and confident wrong answers are penalized.
- **Decision:** Dates, money, spec values, critical path and conflict rules are code. The LLM plans, extracts fields from documents and writes summaries.
- **Alternatives:** Ask the LLM to compare and decide.
- **Consequences:** Exact, testable results. More extraction schemas to write.

### D7 — Confidence from evidence, not self-reported (2026-12-05)
- **Context:** LLMs' "how sure are you" is unreliable.
- **Decision:** Confidence comes from evidence: quotes found in the source, agreement between extraction passes, share of required fields found.
- **Consequences:** Thresholds need tuning in phase 8.

### D8 — Every specialist is its own MCP server (2026-12-05)
- **Context:** The page requires entries callable by another agent, ideally as MCP servers.
- **Decision:** Conductor and each specialist expose MCP over stdio using the official SDK; core logic is a plain function so tests can import it.
- **Consequences:** Amber can use any specialist alone. Process start-up adds latency per call.

### D9 — Mock mailbox, no real emails (2026-12-05)
- **Context:** Sending real email risks spamming real people and needs accounts.
- **Decision:** SQLite-backed mock mailbox; "sent" mail is shown in the dashboard.
- **Consequences:** Safe and repeatable. Real integrations are a Round 2 topic.

### D10 — Held-out project for honest accuracy (2026-12-05)
- **Context:** Judges test on their own examples.
- **Decision:** Project Beta is built by a teammate and never read while writing prompts or code.
- **Consequences:** The Beta score is our honest estimate of how we'll do with judges.

### D11 — Streamlit dashboard (2026-12-05)
- **Context:** A PM needs to approve actions and follow the trail; video needs visuals.
- **Decision:** Streamlit reading the same SQLite file.
- **Alternatives:** React app (more work), CLI only (weak demo).
- **Consequences:** Fast to build; localhost only.

### D12 — PostgreSQL instead of SQLite (2026-12-05) — replaces the storage part of D5, D9 and D11
- **Context:** The team asked for Postgres. SQLite was first chosen because it needs no server, so judges could run the project with nothing installed, and a single-machine demo has only one writer.
- **Decision:** Use a local PostgreSQL 18 database (`amber`) via `psycopg` 3. The event log, outbox, approvals, mock mailbox and POs live there; every row has a `run_id`. The append-only event log design from D5 is unchanged.
- **Why Postgres is better here:** several processes (conductor, specialist servers, Streamlit dashboard) read and write at the same time without SQLite's file locking; unique constraints and transactions make the "never do the same action twice" guarantee exact; `jsonb` for event payloads; `LISTEN/NOTIFY` can wake the dashboard; it's what Kaya would run in production, which helps Round 2.
- **Alternatives:** SQLite (simplest setup, weaker concurrency); hosted free tiers such as Neon or Supabase (no install, but project data leaves the machine and free tiers pause or limit).
- **Consequences:** Judges need Postgres. Mitigation: `scripts/setup_db.py` creates the role and database, and the README offers a one-line Docker command. Credentials live only in `.env` (SECURITY.md §1, §4).

### D13 — Several Gemini keys and models in a fallback chain (2026-12-05)
- **Context:** Free-tier limits are the main risk (D2). The team has three Gemini keys.
- **Decision:** `GEMINI_API_KEYS` holds a list; the client uses key 1 until it's rate-limited, then the next, then the backup model, then Groq/Ollama. `gemini-3.8-flash` is the default model, `gemini-3.5-flash` the backup (2.5 is retired for new keys).
- **Consequences:** Fewer stalls during demos and eval runs. Each key should belong to a different teammate's account to stay within Google's terms.

### D14 — Per-action Postgres advisory lock plus verify-before-retry (2026-12-05)
- **Context:** "Never do the same thing twice" must hold across crashes and when two processes (conductor, MCP server, dashboard-triggered approvals) touch the same action.
- **Decision:** Each side effect takes a session-level `pg_try_advisory_lock` on (run_id, idem_key). Postgres releases it automatically if the process dies. If an earlier attempt exists (intended or failed), the tool's `verify()` checks whether the effect already happened before running it again. After `ACTION_MAX_ATTEMPTS` (5) failures the action is escalated, not retried.
- **Alternatives:** row lock held during the side effect (a crash would roll back the intent record); no lock (two processes could both send).
- **Consequences:** Exactly-once effects as long as each tool supplies a good `verify()`. Tools without `verify()` are retried after a crash and could repeat; every external or irreversible tool must therefore implement it (phase 3).

### D15 — Approval routing by authority limit, then leave, then delegate (2026-12-05)
- **Context:** Approvals must go to someone with authority who is actually available (Alpha: director on leave days 5–9).
- **Decision:** Pick the lowest role whose limit covers the amount (roles with limit 0 never approve; no amount = lowest approving role). If that person is on leave or lacks authority, follow their delegate chain. If nobody qualifies, raise `NoApproverAvailable` so the job escalates instead of routing to someone without authority. Only the routed person may decide, once; an approval is bound to one idempotency key.
- **Consequences:** Safe and predictable. A real deployment may want an "acting role" override; out of scope.

### D16 — What counts as "the same action" for each tool (2026-12-05)
- **Context:** The idempotency key decides what is a repeat. Too broad and real work is skipped; too narrow and duplicates slip through.
- **Decision:** `mailbox.send` key = thread + purpose + sequence number + recipients (not the body, so a reworded reminder is still the same reminder). `purchase_orders.issue` key = package + item + vendor (not the amount, so a changed price can't create a second PO). `submittal_log.update` key = submittal + changes + sim date (a status that flips back on a later day still applies). Every external/irreversible tool carries its key in the stored payload so `verify()` after a restart is exact.
- **Alternatives:** hashing the whole payload (a reworded email would be sent again).
- **Consequences:** The planner must set `sequence` deliberately (reminder 1, 2, ...). Tool outputs are plain dicts with citations rather than Pydantic output models, to keep tools small; the planner reads input schemas from `catalog()`.

### D17 — Specialists: LLM extracts with quotes, code verifies and decides (2026-12-05)
- **Context:** Accuracy is 40% and invented facts are heavily penalized. Live testing showed models skip optional fields, return bare strings, wrap objects in lists and rename keys.
- **Decision:** Extraction schemas make every field required-but-nullable and keep each number inside its quoted object. Every quote must be found on the stated page (or `locate()` finds the real page); every extracted number must literally appear in its quote; otherwise the item becomes "unknown". Vendors match `vendors.json` by exact/containment only. Money, dates, units, need-by, budget and compliance verdicts are code. Lead time P80 uses a stated 25% buffer (no delivery history) and always asks a person. schedule_risk is pure code. Extractions are cached in Postgres keyed by prompt + documents + schema.
- **Consequences:** Bid leveling and spec compliance reproduce Alpha's answer key exactly on fresh runs. Small schema drift from models is tolerated without trusting unverified content. The free tier (20 requests/day/model, D2/ISSUES) makes the cache essential.

### D18 — Plan once with references, not a think-act loop (2026-12-05)
- **Context:** The free tier allows about 20 requests/day/model; a think-act loop (one LLM call per step) would use the day's quota on one job. Plans still need to pass data between steps and act once per item.
- **Decision:** The planner makes one cached call (plus one repair call only if validation fails). Steps pass data with `$step.path` references and `for_each` + `{item.field}` templates, resolved in code (no evaluation). Capability names that are slightly wrong are corrected only when exactly one real capability matches. The conductor adds two internal capabilities: `conductor.evaluate_award` (conflict rules, code) and `conductor.draft_text` (a reviewed draft, 1 LLM call). Permissions like "you may send reminders" are read from the job text by code.
- **Safety rules:** risk comes from the registry; a reference to something that doesn't exist fails the step visibly; only a reference to an empty value (e.g. no acceptable vendor) skips it. Specialist doubts and conflicts don't block reading steps; they are attached to the approval request of the next risky action and shown as acknowledged once that approval is granted.
- **Consequences:** A job costs 1–3 LLM calls. Plans from the small lite model need these guards (live runs showed a made-up capability name, a made-up parameter and a plan that only drafted instead of sending); the prompt and validation now handle each.

### D19 — Simulator, standing follow-ups and partial re-planning (2026-12-05)
- **Context:** 1.3 needs jobs that stay open for days, react to replies, failures, restarts and changes, and never repeat an action, without spending LLM quota on every event.
- **Decision:**
  - The simulator (`amber/sim/replayer.py`) owns simulated time: it delivers scripted events, fires follow-up timers, and retries outages every 30 minutes, one attempt per tick. Its model of the outside world (clock, pending retry, injected outages) is saved in the run row, so a new process resumes identically.
  - The follow-up ladder is code (`amber/conductor/followups.py`): it is derived from sent reminders and inbound mail, with deterministic timer ids, and escalates as a non-blocking issue routed to the PM. Jobs with open follow-ups stay in `waiting_event`.
  - Date slips and price changes re-run only the read steps whose results mention the changed item, PO or vendor, plus their read dependents (`PlanRevised` lists them). Side-effect steps are never re-run.
  - Vendor price revisions reach bid leveling as cited `price_overrides`.
  - Crashes are simulated with a kill switch right after `ActionIntended`. Restart = new DB connection + `executor.recover` + resume.
- **Consequences:** A full simulated week uses only the planner call(s) and an optional summary call. Restarts and outages are exactly-once by construction and covered by tests.

### D20 — One service layer behind the MCP server and the dashboard (2026-12-05)
- **Context:** Amber (over MCP) and a project manager (in the dashboard) must see and do exactly the same things.
- **Decision:** `amber/service.py` holds every job operation: submit, view, approve/reject, answer, advance the clock, report, log. It validates inputs and raises `ServiceError` with short messages. `amber/server.py` (MCP) and `dashboard/app.py` (Streamlit) are thin wrappers around it.
  - MCP tools always return one JSON object (lists are wrapped). Expected errors are raised as the SDK's `ToolError`, so the caller sees the reason; anything else is reported as "internal error (Type)", without tracebacks or connection strings.
  - The dashboard is bound to 127.0.0.1 with usage stats off (`.streamlit/config.toml`). Only the person an approval is routed to gets Approve/Reject buttons. Vendor text is shown with `st.text`.
  - A simulated restart no longer closes the caller's database connection; it opens its own.
- **Consequences:** One place to test (`tests/test_server.py`). Dashboard data reads live in `dashboard/data.py` so they are testable without Streamlit.

### D21 — Evaluation harness design (2026-12-05)
- **Context:** Accuracy is 40% of the score and judges run their own examples. We need repeatable numbers that a broken agent can't pass, within ~20 free LLM requests per day per model.
- **Decision:**
  - 22 YAML scenarios under `eval/scenarios/<project>/`, grouped 1.1 / 1.2 / 1.3. Most give a named plan (`eval/plans.py`) so they test execution without spending quota; 6 omit it to test the real planner (cached per job text).
  - Every scenario runs in its own simulated run with an approval policy applied each simulated morning.
  - Checks are code (`eval/score.py`). The cross-run metrics (duplicate side effects, invented vendors/recipients, citation quotes re-verified against the PDF page) are computed for every scenario.
  - Specialist precision/recall is measured against `ground_truth/`, which only `eval/` reads.
  - The scorer has its own tests showing it fails on wrong counts, duplicates, invented entities and fake quotes.
- **Consequences:** A full run with planner scenarios takes about 30 min on the free tier (mostly model latency); without them about 25 s. Results are written per run with the git commit and the models that answered.

### D22 — Unwrap whole results passed as ids; revise test data only for proven mistakes (2026-12-06)
- **Context:** On Project Beta the planner passed a whole step result (`$s1`) where a tool needed an item id, and answered a schedule-risk question with a lower-level tool. Beta's first run also revealed two mistakes in Beta itself (a restart scheduled after the job had finished; an answer key that ignored a requirement most submittals didn't state).
- **Decision:** The runner unwraps a dict/list argument to the one value of the same field name inside it (`unwrap_ids`), only when exactly one distinct value exists, otherwise it fails visibly as before. Tool and specialist descriptions say what they return and when to use them; the planner prompt asks for exact fields. Test data is revised only when the data itself is wrong, each revision is listed in `data/beta/ISSUES.md`, and first-run results stay on record.
- **Consequences:** Beta re-run 21/21; Alpha unchanged. The corrected answer key exposed a real weakness (multi-part text requirements judged loosely), left open and documented rather than tuned away.

### D23 — Check each part of a text requirement in code (2026-12-06, in progress)
- **Context:** Beta showed the model passes text requirements that are only partly stated (e.g. a tank requirement whose submittal omits bayonet fusing).
- **Decision:** The spec extraction lists each requirement's parts (feature, component, material, certification; not parts implied by a rating, tolerances, test methods or reference conditions). Code marks a part unstated when none of its significant words appears anywhere in the submittal (case/space/hyphen-insensitive); an unstated part makes the requirement "missing". A stated contradiction still counts as a deviation first. Also: years convert to months (re-read from the quote if the model pre-converted), '%' = 'percent', only the first word of a unit counts, duplicate requirement ids get a suffix and are reported under the spec's id.
- **Strictness rule** (written before running the new code; applied to the Beta answer key r3): every feature, component, material or certification a requirement lists must be stated; parts implied by a rating or designation, tolerances, test methods and reference conditions need not be.
- **Consequences:** On gemini-3.8-flash extractions, with stem matching, one status per requirement and the prompt excluding parts implied by a designation (e.g. 'indoor' in NEMA 1): Alpha 22/22 and Beta 21/21, spec compliance 1.0/1.0 on both (Alpha answer key r2 adds V2 silver-plated joints under the same rule). On the weaker lite model the extraction is noisier; the cache keeps the good extraction.

### D24 — Partial requirement gaps escalate; prompts carry no test data (2026-12-06)
- **Context:** Our own audit found prompt examples copied from the test projects. Without them, the per-part keyword check (D23) over-flags parts a rating already implies ("indoor" for NEMA 1) or that are explanations ("seed-oil based"), and on Beta it blocked the correct award.
- **Decision:** Prompts use only generic examples from an unrelated domain, and agent code is scanned for test-data terms. A requirement whose statement exists but doesn't mention every listed part is "missing (partial)" with confidence 0.6: it's still reported and counted, but in award evaluation it becomes a `C1_partial` escalation for the approver instead of a blocking C1. Deviations and requirements not addressed at all still block.
- **Consequences:** Awards stay correct on both projects (22/22, 21/21). Spec-compliance precision is honestly lower (Alpha 0.667, Beta 0.929). The next real improvement is knowing which parts a designation implies, not more prompt examples.

### D25 — Confidence is a fixed level per evidence type; every answer carries one and a source (2026-12-06)
- **Context:** Our audit found DESIGN.md claimed confidence was "computed from evidence" while the code used fixed values per rule; most tool results had no confidence; lead-time findings and drafts cited only a file name or nothing.
- **Decision:** Keep fixed levels, chosen by the kind of evidence (direct record read 1.0, code check on a verified quote 0.9–0.95, keyword gap or stated assumption 0.6, model draft 0.5), and document them as such in DESIGN.md §4; they are not calibrated probabilities. `tools.call` adds `confidence: 1.0` unless a tool sets its own. bid_leveling passes its verified lead-time page and quote (`lead_cite`) to lead_time. A draft keeps only the [source] references whose id or file appears in the data it was given.
- **Consequences:** No quota cost (versions are labels, not cache keys). Calibrating the levels against outcomes needs real project history.

### D26 — Ship the model-answer cache; cache-only evaluation (2026-12-06)
- **Context:** Judges may have no API key or no quota left, and fresh model answers vary, so our numbers weren't reproducible by others.
- **Decision:** Export the Postgres `llm_cache` to `data/llm_cache.jsonl` (answers only) and load it in `amber migrate`. `eval.run --cache-only` (env `AMBER_CACHE_ONLY=1`) fails on a cache miss instead of calling a model. Prompt line endings are normalised before hashing so keys match on every OS. Setup is one script (`scripts/setup.ps1`) plus a Postgres-only `docker-compose.yml`; the app stays in a venv so the same commands work with or without Docker.
- **Consequences:** Anyone reproduces the README numbers exactly with no key. A cache-only run replays our recorded answers; it shows the pipeline is deterministic given those answers, not that fresh answers would score the same (`--fresh` tests that, using quota). The cache must be re-exported after prompt or input changes (`amber cache export`).

### D27 — Ratings imply parts, by a fixed table (2026-12-06)
- **Context:** The per-part check (D23) called "indoor" missing when a submittal said "NEMA 1", which means indoor by definition; Alpha spec precision was 0.667.
- **Decision:** A table in code summarises what each NEMA 250 enclosure type and IEC 60529 IP digit means. A listed part counts as stated if every significant word of it is implied by a rating the submittal states. The table was written from the standards' definitions, before Project Gamma was scored with it.
- **Consequences:** Alpha precision 0.667 -> 1.0 (recall 1.0), Beta unchanged (0.929/0.929; its errors aren't about ratings). Only enclosure ratings are covered; other designations (UL listings, NFPA types) aren't.

### D28 — Explicit delivery/award activities per item (2026-12-06)
- **Decision:** items.json may name `delivery_activity` and `award_activity`; schedule_risk uses them, and falls back to activity names only when they're missing, marking those findings "matched by name" with confidence 0.7 instead of 0.9.
- **Consequences:** Real schedules with any naming work; Alpha sets the fields, Beta still uses names (so both paths stay tested).

### D29 — The planner never falls back to the lite model (2026-12-06)
- **Context:** Most planner variance came from rate limits pushing the planner onto `gemini-3.5-flash-lite`, which plans differently.
- **Decision:** `PLANNER_SKIP_MODELS` (default the lite model) is excluded from planner calls; the planner waits for a stronger model or fails visibly. Document extraction may still use lite.
- **Consequences:** Fewer different plans for the same job; on a day when every stronger model is rate-limited, new jobs stop with a clear error instead of a weaker plan. Not yet measured over repeated fresh runs.

### D30 — Import real schedules and PO lists instead of live connections (2026-12-06)
- **Decision:** `amber import-schedule` (Primavera P6 `.xer`) and `amber import-pos` (any CSV with a column map) write the project files, keep a `.bak`, and validate. Live API connections stay out of scope for now; email stays mocked, and a real connection must be draft-only.
- **Consequences:** A PM can run the agent on their own schedule and PO list today. The XER reader is tested on files written to the published format, not on a real P6 export; non-finish-to-start links are simplified with a warning.
