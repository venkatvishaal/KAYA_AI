# Amber Conductor

A general-purpose construction agent for the Kaya AI Grand Challenge, Track 01 (challenges 1.1, 1.2 and 1.3). Give it a job in plain English. It plans the steps, calls specialist agents, catches when they disagree, asks a person before anything it can't undo, and keeps working across days of simulated events and restarts without repeating an action.

> Status: phases 0-7 built (agent, specialists, simulation, MCP server, dashboard). Evaluation numbers and the one-command demo come in phases 8-9.

## Docs
| File | What's in it |
|---|---|
| [docs/PLAN.md](docs/PLAN.md) | Phases, scope, definition of done, submission checklist |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, flows, why each choice |
| [docs/DESIGN.md](docs/DESIGN.md) | Schemas, risk and approval rules, idempotency, conflict rules, confidence policy |
| [docs/DATA.md](docs/DATA.md) | Synthetic projects, planted problems, event streams, sources |
| [docs/EVAL.md](docs/EVAL.md) | Scenarios and metrics |
| [docs/TOOLS.md](docs/TOOLS.md) | Free-tier stack and fallbacks |
| [docs/PROMPTS.md](docs/PROMPTS.md) | One prompt per phase, status, and what's built so far |
| [docs/ISSUES.md](docs/ISSUES.md) | Problems and free-tier limits hit |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Design decisions log (why each choice, alternatives) |
| [docs/SECURITY.md](docs/SECURITY.md) | Mandatory security rules and pre-push checklist |
| [docs/ATTRIBUTION.md](docs/ATTRIBUTION.md) | Models, libraries, licenses, data sources, AI assistance |

## Tech stack
| Layer | Choice |
|---|---|
| Language | Python 3.12 |
| LLMs (free tier) | Google Gemini `gemini-3.8-flash` (backups `gemini-3.5-flash`, `gemini-3.5-flash-lite`), several keys with automatic switching; Groq and Ollama as fallbacks |
| LLM client | `openai` SDK against OpenAI-compatible endpoints |
| Agent protocol | Model Context Protocol (`mcp` SDK 2.x `MCPServer`, stdio) |
| Database | PostgreSQL 18 via `psycopg` 3 — event log, outbox, approvals, mock mailbox |
| Validation | `pydantic` v2 |
| Documents | `pdfplumber`, `fpdf2` |
| Dashboard | Streamlit |
| Tests / security | `pytest`, `pip-audit` |

Details and reasons: [docs/TOOLS.md](docs/TOOLS.md), [docs/DECISIONS.md](docs/DECISIONS.md).

## Quickstart (development)
```
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
copy .env.example .env          # then add your free Gemini key(s) and a DB password
.venv\Scripts\python scripts\setup_db.py
.venv\Scripts\python -m amber doctor
.venv\Scripts\python -m pytest
```
The full one-command demo comes in phase 9.

## Use it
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
`python -m eval.run --project alpha` runs 22 scenarios (7 general jobs, 6 specialist-orchestration, 9 long-running) and scores them in code. Latest full run: `eval/results/20261205-1915-alpha.md` (commit f58dcd9 + phase 8 changes).

| Metric | Result |
|---|---|
| Task success | **22/22** (1.1: 7/7, 1.2: 6/6, 1.3: 9/9) |
| Duplicate side effects (emails, POs) | **0** |
| Invented vendors / recipients / PO vendors | **0** |
| Citation quotes re-verified on the cited PDF page | **196/196** |
| Restart / crash recovery scenarios | 4/4 |
| Bid leveling vs answer key | exclusions precision 1.0, recall 1.0; leveled totals 4/4 exact; need-by verdicts 4/4 |
| Spec compliance vs answer key | deviations + missing items precision 1.0, recall 1.0 |

**Honest caveats**
- The 6 scenarios that use the real planner vary between runs on the free models: two earlier full runs scored 21/22 (a network outage) and 20/22 (the model returned a slightly different JSON shape). Both causes are fixed and logged in [docs/ISSUES.md](docs/ISSUES.md), but planner output can still vary.
- Scenarios and the Alpha answer key were written by the same team. The held-out Project Beta (built by a teammate, never seen by the code) is still pending; that's the fair test.

## Models, cost and time per run
| What | Model (free tier) | Cost | Time |
|---|---|---|---|
| Planner | `gemini-3.8-flash`, falls back to `gemini-3.5-flash`, then `gemini-3.5-flash-lite` | USD 0 | ~30 s - 5 min fresh (free-tier latency), instant when cached |
| Bid leveling (4 bids) | same chain | USD 0 | ~2 min fresh, ~0.2 s cached |
| Spec compliance (spec + 4 submittals) | same chain | USD 0 | ~40 s - 2 min fresh, ~0.2 s cached |
| Schedule risk, lead time, conflict rules, CPM, approvals, follow-ups | none (code) | USD 0 | milliseconds |

Free tier limit: about 20 requests per day per model, shared by keys in one Google project. Every extraction and plan is cached in Postgres, so repeat runs cost nothing.

## Data sources
All data is synthetic or modelled on public sources; see [docs/DATA.md](docs/DATA.md) and `data/sources.md`.
