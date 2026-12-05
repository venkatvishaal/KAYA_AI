# Amber Conductor

A general-purpose construction agent for the Kaya AI Grand Challenge, Track 01 (challenges 1.1, 1.2 and 1.3). Give it a job in plain English. It plans the steps, calls specialist agents, catches when they disagree, asks a person before anything it can't undo, and keeps working across days of simulated events and restarts without repeating an action.

> Status: planning. The quickstart, results and cost table will be filled in during phase 9.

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
| LLMs (free tier) | Google Gemini `gemini-3.8-flash` (backup `gemini-3.5-flash`), several keys with automatic switching; Groq and Ollama as fallbacks |
| LLM client | `openai` SDK against OpenAI-compatible endpoints |
| Agent protocol | Model Context Protocol (`mcp` SDK, FastMCP, stdio) |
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

## Models, cost and time per run
_Phase 8–9._

## Data sources
All data is synthetic or modelled on public sources; see [docs/DATA.md](docs/DATA.md) and `data/sources.md`.
