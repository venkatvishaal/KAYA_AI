# Issues

Anything that didn't work, hit a free-tier limit, or was skipped. Newest first.

| Date | Phase | Issue | Impact | Status / workaround |
|---|---|---|---|---|
| 2026-12-05 | 6 | Lite-model planner returned `assumptions` as a dict, didn't know query results contain vendor emails (asked a question instead of sending), and `draft_text` used key `summary` instead of `text` | First runs ended in a question / a failed summary step | Fixed: tolerant parsing for both, output fields documented in tool descriptions. The safe fallback (ask a person, do nothing) worked each time |
| 2026-12-05 | 5 | Planner on `gemini-3.5-flash-lite` (3.8/3.5 quota used up): invented a capability name, invented `drawing_review_days: 5`, once drafted reminders instead of sending, and referenced `$s5.data.po_args` on a flat result | Would have skipped the PO step silently | Fixed: unique-name correction, repair call, prompt rules, `.data` alias, bad references now fail loudly (tests added). Re-check plan quality on `gemini-3.8-flash` when quota resets |
| 2026-12-05 | 4 | **Gemini free tier: 20 requests/day per model**, and all 3 keys share the same quota (429 `generate_content_free_tier_requests`, limit 20). `gemini-3.7-flash` counts against the 3.8 quota. Hit during live testing; resets daily | Fresh (uncached) runs stop after ~20 extractions per model per day; eval in phase 8 will need care | Added `gemini-3.5-flash-lite` as 3rd fallback (passed the spec-compliance live test). LLM cache in Postgres makes repeat runs free. **User action:** use keys from teammates' *separate* Google accounts (separate quota each), and add a free Groq key as fallback |
| 2026-12-05 | 0 | Postgres app role/database not created: needs the `postgres` superuser password, which only the user should type | `doctor` shows database FAIL; blocks phase 2 | **User action:** run `.venv\Scripts\python scripts\setup_db.py` |
| 2026-12-05 | 0 | Gemini keys were pasted in chat | Keys are in the chat transcript | Consider rotating them in AI Studio later; they're now only in `.env` (git-ignored) |
| 2026-12-05 | 0 | `gemini-2.5-flash` returns 404 ("no longer available to new users"); `gemini-flash-latest` returned 503 (overloaded) | None now | Using `gemini-3.8-flash`, backup `gemini-3.5-flash` |
| 2026-12-05 | 0 | Ollama not installed on the dev machine | Offline fallback and "private deployment" demo unavailable until installed | Optional; install from ollama.com if needed |
