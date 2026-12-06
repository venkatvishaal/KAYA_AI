# Attribution

Everything this project uses that we didn't write, and how it's credited. Update it whenever a library, model, data source or reference is added. Re-check every license on the package's PyPI page or repository before submission (phase 9).

## Team
**Team name:** AMBER-CON

| Name | Affiliation | Role |
|---|---|---|
| VENKATVISHAAL T S | SASTRA DEEMED UNIVERSITY | Student |
| SAIRAMKRITHIK S | SASTRA DEEMED UNIVERSITY | Student |

## AI assistance
Parts of the planning, documentation and code were written with AI coding assistants (Claude Code). The team reviewed, tested and is responsible for all submitted work.

## Language models (used at run time)
| Model / provider | Terms | Use |
|---|---|---|
| Gemini models via Google AI Studio (free tier) | Google AI Studio / Gemini API terms | Planning, document extraction, summaries |
| `openai/gpt-oss-120b` via Groq (free tier) | Groq terms + the model's own license (open-weight; verify on the model card) | Fallback when all Gemini keys are rate-limited |
| Open-weight models via Ollama (local) | Each model's own license | Offline fallback |

Exact model names and versions used for the reported results are recorded in `eval/results/` and the README.

## Software libraries
| Library | License (checked 2026-12-05 from installed package metadata) | Use |
|---|---|---|
| `mcp` 2.x (Model Context Protocol Python SDK) | MIT | MCP servers and test client |
| `openai` (Python client) | Apache-2.0 | LLM client |
| `pydantic` | MIT | Schemas and validation |
| `pdfplumber` | MIT | PDF reading |
| `fpdf2` | LGPL-3.0 | Synthetic PDF generation (used as an unmodified library) |
| `PyYAML` | MIT | YAML |
| `python-dotenv` | BSD-3-Clause | `.env` loading |
| `streamlit` | Apache-2.0 | PM dashboard (`dashboard/app.py`) |
| `pytest` | MIT | Tests |
| `pip-audit` | Apache-2.0 | Dependency vulnerability scan |
| `psycopg` 3 | LGPL-3.0 | PostgreSQL driver (used as an unmodified library) |
| PostgreSQL 18 | PostgreSQL License | Database |
| Python 3.12 | PSF License | Runtime |

Dev-only tools: MCP Inspector (`@modelcontextprotocol/inspector`), Claude Desktop (free plan) for the demo.

## Data and references
- All project data (Project Alpha, Project Beta) is synthetic and written by the team. See `docs/DATA.md`.
- Vendor and person names are fictional; any resemblance to real companies or people is unintended. Emails use the reserved `example.com` domain.
- MasterFormat® is a registered trademark of the Construction Specifications Institute (CSI). We use section numbering for realism only.
- Enclosure-rating meanings in `specialists/spec_compliance/core.py` are plain-word summaries of the NEMA 250 enclosure type definitions (National Electrical Manufacturers Association) and the IEC 60529 IP code digits; no text is copied.
- The Primavera P6 `.xer` reader follows the publicly documented XER layout (`%T` table, `%F` fields, `%R` rows; TASK and TASKPRED tables). Primavera is a trademark of Oracle.
- Project Gamma (`data/gamma/`, fire pumps) was written by an AI teammate (a Claude Sonnet subagent) that was not shown the agent's code or prompts; see `data/gamma/README.md`.
- Public pages used as models for spec fields or lead-time ranges are listed with URL and access date in `data/sources.md`. Their text is paraphrased, not copied.

## Ideas and techniques
| Idea | Source |
|---|---|
| Outbox pattern / idempotency keys | Common distributed-systems practice |
| Event sourcing | Common software architecture pattern |
| Critical Path Method (CPM) | Standard project scheduling method |

Add a row with a link if a paper, blog post or open-source project inspired a technique.
