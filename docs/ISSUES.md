# Issues

Anything that didn't work, hit a free-tier limit, or was skipped. Newest first.

| Date | Phase | Issue | Impact | Status / workaround |
|---|---|---|---|---|
| 2026-12-05 | 0 | Postgres app role/database not created: needs the `postgres` superuser password, which only the user should type | `doctor` shows database FAIL; blocks phase 2 | **User action:** run `.venv\Scripts\python scripts\setup_db.py` |
| 2026-12-05 | 0 | Gemini keys were pasted in chat | Keys are in the chat transcript | Consider rotating them in AI Studio later; they're now only in `.env` (git-ignored) |
| 2026-12-05 | 0 | `gemini-2.5-flash` returns 404 ("no longer available to new users"); `gemini-flash-latest` returned 503 (overloaded) | None now | Using `gemini-3.8-flash`, backup `gemini-3.5-flash` |
| 2026-12-05 | 0 | Ollama not installed on the dev machine | Offline fallback and "private deployment" demo unavailable until installed | Optional; install from ollama.com if needed |
