# Amber Conductor — Kaya AI Grand Challenge, Track 01

Read `docs/PROMPTS.md` first: its Status table says which phase is next, and "Built so far" says what exists.

Rules:
- Free-tier tools only (`docs/TOOLS.md`). If something fails or hits a limit, write it in `docs/ISSUES.md` and tell the user; never switch to a paid service.
- After finishing a phase, follow the Handoff rule in `docs/PROMPTS.md`: mark it done, update "Built so far", rewrite the next phase's prompt to match what was actually built.
- Never read `data/beta/` (except its README) or any `ground_truth/` while writing prompts or agent code (only the eval scorer may). Exception: a session building Project Beta follows `data/beta/PROMPTS.md` and its read/write rules instead.
- Every claim needs a citation; never invent vendors, part numbers, prices or sources.
- Deterministic logic (dates, money, spec values, CPM, conflicts) is code, not LLM.
- Run `pytest` before finishing any phase.
- Follow `docs/SECURITY.md` and pass its checklist before finishing a phase or pushing.
- Record new design choices in `docs/DECISIONS.md`; record new libraries, models or data sources in `docs/ATTRIBUTION.md`.
