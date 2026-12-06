# AMBER-CON (Amber Conductor)

A general-purpose construction agent for the Kaya AI Grand Challenge, Track 01, **Student division**. Give it a job in plain English. It plans the steps, calls specialist agents, catches when they disagree, asks a person before anything it can't undo, and keeps working across days of simulated events and restarts without repeating an action.

**What it does**
- **Any job, end to end (1.1):** a job in plain English becomes a checked plan of steps over 14 tools, 4 specialist agents and 2 internal steps. Unclear or impossible jobs get a question instead of a guess.
- **A conductor for specialists (1.2):** bid leveling, spec compliance, lead time and schedule risk each run as their own MCP server. Conflict rules in code catch it when they disagree; for example, the cheapest on-time bid is missing its seismic certificate, so the next bid is chosen and its excluded scope is flagged.
- **Work that takes days (1.3):** jobs stay open, chase silent vendors on a business-day ladder, update the log when vendors reply, retry outages, survive crashes and restarts, and re-plan only what a date slip or price change touches. An append-only Postgres event log and idempotency keys mean no email or PO is ever sent twice.
- **Trust:** every finding cites a file + page + exact quote (re-verified in code) or a row. Confidence comes from evidence. Anything irreversible needs an approval bound to that exact action, routed by authority limit and leave. Vendor text is treated as untrusted data (a prompt-injection email in the demo is ignored).

## Quickstart for judges (about 10 minutes)
Needs Python 3.12 and either Docker or a local PostgreSQL. **No API key is needed to run the demo and the evaluation:** the repo ships every model answer they use in `data/llm_cache.jsonl`, loaded by `amber migrate`. A free Google AI Studio key (https://aistudio.google.com) is only needed for new jobs or your own documents.

**One step (Windows):**
```
git clone <this repo> && cd <repo>
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```
It creates `.venv`, installs the app, writes `.env` with a random database password, sets up the database (skipped if `.env` already connects; otherwise your local Postgres if one runs on port 5432, asking once for its superuser password, else `docker compose` if Docker Desktop is running), creates the tables and loads the cache. It takes about 6 minutes, mostly `pip install`. Then run `.venv\Scripts\python -m amber demo`.

**By hand (any OS).** Commands are for Windows; on macOS/Linux use `.venv/bin/python` instead of `.venv\Scripts\python`.
```
git clone <this repo> && cd <repo>
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
copy .env.example .env
```
Edit `.env`: replace both `CHANGE_ME` with a password of your choice, and optionally put your key in `GEMINI_API_KEYS=`. Then start the database, either with Docker:
```
docker compose up -d --wait
```
or with your local Postgres superuser:
```
.venv\Scripts\python scripts\setup_db.py
```
Create the tables, load the cached model answers, and run the demo and tests:
```
.venv\Scripts\python -m amber migrate
.venv\Scripts\python -m amber demo
.venv\Scripts\python -m pytest
```
`amber doctor` checks your keys and the database (it needs a key).
`amber demo` runs the two showcase jobs on the synthetic Project Alpha: ordering the 480 V switchgear (specialists, conflicts, approval by the deputy, one PO) and chasing late submittals through a simulated week (replies, outage retries, a restart, an escalation, a date slip, an injection email). Add `--offline` to use ready-made plans instead of the planner model. With the shipped cache loaded, nothing calls a model; on your own documents the first run calls the free model (a few minutes) and later runs are cached. `amber cache export` writes your cache back to `data/llm_cache.jsonl`.

## Use it
**Your own documents:** `.venv\Scripts\python -m amber new-project mydata`, then follow [docs/USE_YOUR_OWN_DATA.md](docs/USE_YOUR_OWN_DATA.md) (fill in the folder, add PDFs, validate, run).

**Command line**
```
.venv\Scripts\python -m amber run --job "Get the 480 V switchgear package for Project Alpha ordered by 2027-03-15 within budget"
.venv\Scripts\python -m amber approve <approval_id> --as P3
.venv\Scripts\python -m amber sim --job "Chase every submittal more than a week late, update the log as vendors reply, and tell me which ones put the schedule at risk, you may send reminders" --events standard_week
```

**From Amber or any MCP client (e.g. Claude Desktop).** Add this to `claude_desktop_config.json` (use your own absolute paths):
```json
{
  "mcpServers": {
    "amber-conductor": {
      "command": "C:\\path\\to\\KAYA_AI\\.venv\\Scripts\\python.exe",
      "args": ["-m", "amber.server"],
      "cwd": "C:\\path\\to\\KAYA_AI"
    }
  }
}
```
Tools: `submit_job`, `job_status`, `list_approvals`, `approve`, `reject`, `answer_question`, `advance_clock`, `get_report`, `get_log`, `list_capabilities`. Each specialist is also its own MCP server: `python -m specialists.<bid_leveling|spec_compliance|lead_time|schedule_risk>.server`.

**Project manager dashboard** (localhost only):
```
.venv\Scripts\streamlit run dashboard/app.py
```
Pick a run, choose who you are acting as, and approve or reject what is routed to you. Tabs: overview, approvals, plan, timeline, findings with sources, mailbox (vendor text shown as untrusted plain text), cost.

## Results (evaluation on Project Alpha)
`python -m eval.run --project alpha --cache-only` runs 22 scenarios (7 general jobs, 6 specialist-orchestration, 9 long-running) and scores them in code. Latest full run: `eval/results/20261206-1524-alpha.md` (generic prompts, no test-data examples; see disclosure below).

| Metric | Result |
|---|---|
| Task success | **22/22** (1.1: 7/7, 1.2: 6/6, 1.3: 9/9) |
| Duplicate side effects (emails, POs) | **0** |
| Invented vendors / recipients / PO vendors | **0** |
| Citation quotes re-verified on the cited PDF page | **171/171** |
| Restart / crash recovery scenarios | 4/4 |
| Bid leveling vs answer key | exclusions precision 1.0, recall 1.0; leveled totals 4/4 exact; need-by verdicts 4/4 |
| Spec compliance vs answer key | deviations + missing items **precision 1.0, recall 1.0** (was 0.667 before ratings like NEMA 1 were read as implying 'indoor', DECISIONS D27) |

**Project Beta (second synthetic project, not blind)**: a pad-mounted transformer job with different equipment, layouts, wording, dates, units and events, built after the agent by the same author (see `data/beta/README.md`). First run, no agent changes: **14/21** (4 free-tier rate limits, 2 builder mistakes, 1 planner weakness). Latest run (`eval/results/20261206-1526-beta.md`, generic prompts, cache-only): **21/21**, 0 duplicates, 0 invented entities, citations 275/275, bid leveling 6/6 exact, spec compliance **precision 0.929 / recall 0.929** (one 'part' false alarm, one missed aluminum-windings deviation). Every change and answer-key revision is listed in `data/beta/ISSUES.md`.

**Project Gamma (blind, first run, no changes after)**: fire pump sets, 14 requirements, 3 vendors, built by an AI teammate (a Claude Sonnet subagent) that never saw the agent's code or prompts, with the answer key written before any run (`data/gamma/README.md`). Spec compliance: **precision 0.667, recall 0.6** (6 of 10 planted problems found, 3 false alarms all on one requirement, 1 unknown). Misses include a deviation that needs a flow-unit conversion (L/s vs gpm) the code doesn't do. This is the fairest number we have, and it's lower than Alpha and Beta, which were tuned on. We have not changed the agent after seeing it.

**Disclosure: test-data contamination, found in our own audit and removed**
On 2026-12-06 we found that the spec-extraction prompt contained examples copied from our own test projects (Beta's tank requirement wording and Alpha's "NEMA 1 / indoor"), and two other prompts used Alpha file and submittal ids as examples. With those examples, both projects scored spec compliance 1.0 / 1.0. We replaced them with generic examples from an unrelated domain and re-ran everything: scenarios still passed (22/22, 21/21), while clean-prompt spec compliance dropped to 0.667 / 1.0 (Alpha) and 0.929 / 0.929 (Beta). Partial "not every listed part is mentioned" gaps now escalate to the approver instead of blocking an award (`DECISIONS D24`). Afterward, `DECISIONS D27` added a standards-based NEMA 250 / IEC 60529 enclosure-rating lookup table in code (written before Project Gamma was run), bringing Alpha back to 1.0 / 1.0 while Beta remains 0.929 / 0.929. All Alpha and Beta numbers were reached after fixes made while looking at those two projects.

**Honest caveats**
- The 6 scenarios that use the real planner vary between runs on the free models: two earlier full runs scored 21/22 (a network outage) and 20/22 (the model returned a slightly different JSON shape). Both causes are fixed and logged in [docs/ISSUES.md](docs/ISSUES.md), and `PLANNER_SKIP_MODELS` (`DECISIONS D29`) now prevents the planner from falling back to the lite model, though fresh planner output can still vary.
- Reproducing the numbers: `--cache-only` replays the exact model answers shipped in `data/llm_cache.jsonl` and never calls a model, so anyone gets the same result with no quota. A fresh run (`--fresh`) asks the models again, and their answers can differ.
- Scenarios and answer keys for Alpha and Beta were written by the team and tuned on; **Project Gamma** is our blind check (built by an AI teammate with no access to agent code or prompts), and an external judge-provided dataset has not been tested yet.

## Models, cost and time per run
| What | Model (free tier) | Cost | Time |
|---|---|---|---|
| Planner | `gemini-3.8-flash`, falls back to `gemini-3.5-flash`, then `gemini-3.5-flash-lite` | USD 0 | ~30 s - 5 min fresh (free-tier latency), instant when cached |
| Bid leveling (4 bids) | same chain | USD 0 | ~2 min fresh, ~0.2 s cached |
| Spec compliance (spec + 4 submittals) | same chain | USD 0 | ~40 s - 2 min fresh, ~0.2 s cached |
| Schedule risk, lead time, conflict rules, CPM, approvals, follow-ups | none (code) | USD 0 | milliseconds |

Free tier limit: about 20 requests per day per model, shared by keys in one Google project. Every extraction and plan is cached in Postgres, so repeat runs cost nothing.

## Tech stack
| Layer | Choice |
|---|---|
| Language | Python 3.12 |
| LLMs (free tier) | Google Gemini `gemini-3.8-flash` (backups `gemini-3.5-flash`, `gemini-3.5-flash-lite`), several keys with automatic switching; Groq and Ollama as fallbacks |
| LLM client | `openai` SDK against OpenAI-compatible endpoints |
| Agent protocol | Model Context Protocol (`mcp` SDK 2.x `MCPServer`, stdio) |
| Database | PostgreSQL 18 via `psycopg` 3 — event log, outbox, approvals, mock mailbox, LLM cache |
| Validation | `pydantic` v2 |
| Documents | `pdfplumber`, `fpdf2` |
| Dashboard | Streamlit |
| Tests / security | `pytest`, `pip-audit` |

Details and reasons: [docs/TOOLS.md](docs/TOOLS.md), [docs/DECISIONS.md](docs/DECISIONS.md).

## Docs
| File | What's in it |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, flows, why each choice |
| [docs/DESIGN.md](docs/DESIGN.md) | Schemas, risk and approval rules, idempotency, conflict rules, confidence policy, plans, long-running jobs |
| [docs/DATA.md](docs/DATA.md) | Synthetic projects, planted problems, event streams, sources |
| [docs/EVAL.md](docs/EVAL.md) | Scenarios and metrics |
| [docs/TOOLS.md](docs/TOOLS.md) | Free-tier stack and fallbacks |
| [docs/ISSUES.md](docs/ISSUES.md) | Problems and free-tier limits hit, and how each was handled |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Design decisions log (why each choice, alternatives) |
| [docs/SECURITY.md](docs/SECURITY.md) | Security rules and pre-push checklist |
| [docs/ATTRIBUTION.md](docs/ATTRIBUTION.md) | Models, libraries, licenses, data sources, AI assistance |
| [docs/USE_YOUR_OWN_DATA.md](docs/USE_YOUR_OWN_DATA.md) | How to run the agent on your own bids, specs and submittals |

## Round 2 roadmap
- **Production connectors behind the same idempotent outbox:** Draft-only Microsoft Graph / Gmail integration for `mailbox`, ERP PO adapters, and validating `amber import-schedule` against real Primavera P6 `.xer` exports from live jobs.
- **Broader engineering unit & designation coverage:** General dimensional unit conversion (fixing the `L/s` vs `gpm` flow-unit miss found on Project Gamma) and standard designation tables beyond NEMA/IEC enclosures (e.g., UL / NFPA ratings).
- **Empirical lead-time modeling:** Replace the fixed 25% $P_{80}$ buffer with distributions learned from historical vendor delivery records.
- **Private deployment & additional specialists:** Local open-weight inference via Ollama, plus vendor pre-qualification and automated submittal-register tagging MCP servers.

## Known limits
- Free-tier models: about 20 requests per day per model, with variable latency. The planner's output can vary between runs (see Results caveats). The cache and the 3-model fallback absorb most of it.
- Email and the PO system are mocked; schedules and PO lists can be imported from real exports (`amber import-schedule` reads Primavera P6 `.xer`; `amber import-pos` maps any ERP CSV). See [Connecting real systems](docs/USE_YOUR_OWN_DATA.md#connecting-real-systems). The XER import is tested on files written to the published format, not yet on a real P6 export.
- Lead time P80 uses a stated 25% buffer, because there is no delivery history yet; it always asks a person to confirm.
- Bid lead times are understood only when stated in **weeks**, counted from the order ("12 weeks ARO", "11 weeks after receipt of order") or from drawing approval ("20 weeks after approved drawings", plus the stated drawing weeks and a 14-day review). Lead times in days or months, or a fixed ship date ("ship by 1 March"), aren't converted: the bid's lead time is reported as unverified and the bid isn't awarded automatically. Bid and price-validity dates are read in ISO and common written forms.
- One project at a time per run; one Postgres database; the dashboard is localhost only.

## Team
**Team name:** AMBER-CON

| Name | Affiliation | Role |
|---|---|---|
| VENKATVISHAAL T S | SASTRA DEEMED UNIVERSITY | Student |
| SAIRAMKRITHIK S | SASTRA DEEMED UNIVERSITY | Student |

## Data sources
All data is synthetic or modelled on public sources; see [docs/DATA.md](docs/DATA.md) and `data/sources.md`. Libraries, models and licenses: [docs/ATTRIBUTION.md](docs/ATTRIBUTION.md).
