# Architecture

## Big picture

```
                 ┌──────────────────────────────────────────────┐
  Amber / Claude │  MCP client (Claude Desktop, MCP Inspector,  │
  / judges ─────▶│  or our CLI)                                 │
                 └───────────────┬──────────────────────────────┘
                                 │ MCP (stdio)
                 ┌───────────────▼──────────────────────────────┐
                 │  amber-conductor MCP server                  │
                 │  tools: submit_job, job_status, approve,     │
                 │         reject, advance_clock, get_report    │
                 └───────────────┬──────────────────────────────┘
                                 │
   ┌─────────────────────────────▼─────────────────────────────────┐
   │ CONDUCTOR (amber/conductor)                                   │
   │  planner ─▶ context checker ─▶ router ─▶ step runner          │
   │       ▲                                     │                 │
   │       └──── replanner ◀── conflict rules ◀──┘                 │
   └───────┬──────────────────────┬─────────────────────┬──────────┘
           │                      │                     │
   ┌───────▼────────┐   ┌─────────▼─────────┐  ┌────────▼──────────┐
   │ DURABLE CORE   │   │ PROJECT TOOLS     │  │ SPECIALISTS (MCP) │
   │ event store    │   │ mailbox (mock)    │  │ bid_leveling      │
   │ job state      │   │ files / specs     │  │ spec_compliance   │
   │ action executor│   │ submittal log     │  │ lead_time         │
   │ (idempotent)   │   │ purchase orders   │  │ schedule_risk     │
   │ approval queue │   │ schedule + CPM    │  └───────────────────┘
   │ action log     │   └───────────────────┘
   └───────┬────────┘
           │ PostgreSQL (local; every row tagged with run_id)
   ┌───────▼────────────────────────────────────────────────────┐
   │ SIMULATOR: simulated clock + event replayer + fault inject │
   └────────────────────────────────────────────────────────────┘
   ┌────────────────────────────────────────────────────────────┐
   │ PM DASHBOARD (Streamlit): approvals, trail, timeline       │
   └────────────────────────────────────────────────────────────┘
```

## Components

| Component | Path | Job |
|---|---|---|
| LLM client | `amber/llm.py` | One function `complete(messages, schema=None)`; OpenAI-compatible, provider set in `.env`; logs tokens, cost and latency |
| Schemas | `amber/schemas.py` | Pydantic models shared by every part (see DESIGN.md) |
| Event store | `amber/core/store.py` | Append-only `events` table; job state is rebuilt from events |
| Action executor | `amber/core/executor.py` | Runs a side effect only if its idempotency key is new; outbox pattern |
| Approval queue | `amber/core/approvals.py` | Holds irreversible or low-confidence actions until a person approves |
| Tools | `amber/tools/*.py` | Mailbox, files, submittal log, PO, schedule; each declares a risk level |
| CPM | `amber/tools/schedule.py` | Critical path and float from the schedule (stdlib, no LLM) |
| Specialists | `specialists/<name>/server.py` | Each is its own MCP server; structured in, structured out |
| Conductor | `amber/conductor/*.py` | Plan, check context, route, run, check conflicts, re-plan, report |
| Simulator | `amber/sim/*.py` | Simulated clock, scripted event streams, fault injection |
| MCP server | `amber/server.py` | Exposes the conductor to Amber and other agents |
| Dashboard | `dashboard/app.py` | Streamlit view of the same Postgres database |
| Evaluation | `eval/` | Scenarios, scorer, results table |

## Key flows

### A job, start to finish
1. `submit_job(text)` writes `JobSubmitted`.
2. **Planner** turns the text into a `Plan` (list of `Step`s, each with tool or specialist, inputs, risk).
3. **Context checker** lists what the plan needs against what the data has. Gaps become `Question`s in the approval queue; the job waits.
4. **Step runner** runs each step:
   - read-only and reversible steps run straight away;
   - external or irreversible steps, or confidence < 0.7, go to the approval queue;
   - every side effect goes through the executor with an idempotency key.
5. **Conflict rules** compare specialist outputs (see DESIGN.md). A conflict creates an escalation, never a silent choice.
6. **Report** is built from events, with a citation on every line.

### Restart
On start, the conductor replays `events` for every open job, rebuilds state, and continues from the last completed step. The executor checks the outbox before every side effect, so a step that sent an email before the crash is not sent again.

### Simulated days
The simulator owns the clock. `advance_clock(hours)` delivers scripted events due in that window (vendor replies, date slips, price changes, tool failures, restarts). The conductor reacts to each event and may re-plan the affected steps only.

## Process and transport
- Everything runs locally in Python 3.12.
- Specialists run as MCP stdio servers launched by the conductor (official `mcp` Python SDK). For tests they can also be imported directly.
- One local PostgreSQL database (`amber`). Each run (demo, test, eval scenario) gets a `run_id`; every table row carries it, so runs never mix. The dashboard reads the same database.
- No real emails are sent. The mailbox is a mock stored in Postgres; "sent" mail is stored and visible in the dashboard.

## Why these choices
- **PostgreSQL + event log** instead of a workflow engine (DECISIONS D12): free and open source, handles several processes at once (conductor, specialists, dashboard), real transactions and unique constraints for idempotency keys, and it's what production systems use. Cost: judges must have Postgres running; the README gives a one-line Docker command as an alternative to a local install.
- **OpenAI-compatible client**: Gemini, Groq and Ollama all speak it, so switching free providers is a `.env` change.
- **Rules for conflicts, LLM for language**: deterministic checks (dates, money, spec values) are code, so they're exact and testable. The LLM reads documents and writes text.
