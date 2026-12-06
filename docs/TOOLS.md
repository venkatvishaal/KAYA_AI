# Tech Stack and Free-Tier Tools

Rule: **free tier only**. If a tool stops working or hits its limit, stop and report it in `docs/ISSUES.md` (and tell the team) rather than switching to something paid.

## Tech stack at a glance
| Layer | Choice | Free? | Why |
|---|---|---|---|
| Language | Python 3.12 | Yes | Best library support for LLMs, PDFs and MCP |
| LLM (default) | Google Gemini via AI Studio: `gemini-3.8-flash`, backups `gemini-3.5-flash`, `gemini-3.5-flash-lite` | Free tier, rate-limited | Strong document reading; free |
| LLM (fallback) | Groq (open-weight models), Ollama (local) | Free tier / free | When Gemini is limited or for offline use |
| LLM client | `openai` Python SDK against OpenAI-compatible endpoints | Yes | One client for every provider (DECISIONS D3) |
| Agent protocol | Model Context Protocol, official `mcp` SDK 2.x (`MCPServer`, formerly FastMCP), stdio | Yes | Required: Amber must be able to call our agents |
| Database | PostgreSQL 18 (local) via `psycopg` 3 | Yes, open source | Event log, outbox, approvals, mock mailbox (DECISIONS D12) |
| Schemas | `pydantic` v2 | Yes | Structured input/output, LLM output validation |
| Documents | `pdfplumber` (read), `fpdf2` (generate synthetic PDFs) | Yes | Page numbers for citations |
| Config | `python-dotenv`, `.env` | Yes | Keeps secrets out of code |
| Dashboard | `streamlit` | Yes | PM approval queue, trail, timeline |
| Tests and security | `pytest`, `pip-audit` | Yes | Tests; dependency vulnerability scan |
| Dev tools | git, MCP Inspector (Node.js), Claude Desktop free plan, Docker (optional) | Yes | Version control, manual MCP testing, demo |

## Language models
| Provider | Free tier | Use | Env |
|---|---|---|---|
| **Google AI Studio (Gemini)** | Free keys, limits per minute and per day | Default | `GEMINI_API_KEYS` (comma-separated), `GEMINI_MODELS` |
| **Groq** | Free key, rate-limited | Fallback | `GROQ_API_KEY`, `GROQ_MODEL` |
| **Ollama** (local) | Free, no limits; needs a decent CPU/GPU | Offline fallback, "private deployment" | `OLLAMA_MODEL`, add `ollama` to `LLM_FALLBACKS` |

**How fallback works (`amber/llm.py`):** endpoints are tried in order: model 1 with key 1, key 2, key 3, then model 2 with each key, then Groq, then Ollama. A key that gets HTTP 429 (limit reached) rests for 60 s and the next one is used. A bad key or retired model is skipped for the rest of the run. Overload errors (503) move to the next endpoint, then retry with backoff, at most 3 passes.

**Note on several keys:** use one key per teammate (each from their own Google account). Creating extra keys just to get around Google's rate limits may break Google's terms.

**Measured free-tier limit (2026-12-05): 20 requests per day per model, shared by all keys in the same Google project.** Three keys from one account do not add quota. The 3rd fallback model `gemini-3.5-flash-lite` has its own quota. Every extraction is cached in Postgres (`llm_cache`), so re-running the same documents costs nothing.

Checked on 2026-12-05 with `python -m amber doctor`: `gemini-3.8-flash` and `gemini-3.5-flash` answer on all three keys; `gemini-2.5-flash` is no longer offered to new users; `gemini-flash-latest` returned 503 (overloaded) at the time.

## Database
- Local PostgreSQL, database `amber`, role `amber` (not the superuser).
- One-time setup: `python scripts/setup_db.py` (asks for the `postgres` superuser password, creates the role and database from `DATABASE_URL`).
- Alternative for judges without Postgres installed: `docker compose up -d --wait` (`docker-compose.yml`, Postgres 18 bound to 127.0.0.1, password from `AMBER_DB_PASSWORD` in `.env`), or run `scripts\setup.ps1`, which does everything.
- `amber migrate` also loads the shipped model-answer cache `data/llm_cache.jsonl`, so the demo and `eval.run --cache-only` need no API key.

## Not used, on purpose
LangChain and other agent frameworks (the loop is small, and judges grade "deeper than an API call"); vector databases (project data is small enough to read directly); Temporal (needs its own server; the Postgres event log is enough); hosted databases (data would leave the machine).

## Environment found on this machine (2026-12-05)
| Tool | Status |
|---|---|
| Python 3.12.4 | OK, venv in `.venv/` |
| git 2.52 | OK |
| PostgreSQL 18.3 | Installed and running on localhost:5432; role and database `amber` configured |
| Docker 29.9 | Installed (optional) |
| Ollama | Optional (for local offline fallback) |
| Node.js | Optional (only for MCP Inspector) |
