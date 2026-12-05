# Project Beta — held-out test project (brief for one teammate)

Project Beta checks that the agent works on data it has never seen, which is how judges will test it. **Whoever builds Beta must not write agent prompts or code**, and the rest of the team must not open `data/beta/` (except this README) until the phase 8 evaluation run.

## What to build
Same file formats as `data/alpha/` (see `docs/DATA.md` and `amber/schemas.py`), different content:
- **Different project:** e.g. an office or hospital tower, or a second data center with different numbering. Pick your own `sim_start` (a Monday) and need-by dates.
- **Different main package:** e.g. a 2.5 MVA pad-mounted transformer, chillers, or a generator package, with its own spec section (written by you, modelled on public guide specs, no copied text).
- **5–8 bids** for that package in a *different layout* from Alpha's (tables, different headings, exclusions phrased differently, one bid with pricing in an appendix).
- **Product data** for each bidder with at least: one numeric deviation, one missing required document, one compliant submittal.
- **Submittal log** with 6–10 rows: at least 2 late more than a week (one critical, one with float), 1 late less than a week.
- **Schedule** (`schedule.csv`) of 15–30 activities (delivery activity names contain "deliver"/"supply"/"shipment", award activities "award"/"PO"/"purchase"); compute float yourself to fill in ground truth.
- **People** with one approver on leave during the simulation and a delegate.
- **Event streams** (`events/*.yaml`) including a late reply, a silent vendor, a tool failure, a restart, a date slip, a price change and one prompt-injection email.
- **Ground truth** (`ground_truth/*.json`) in the same shape as Alpha's.
- Use different synthetic company and person names from Alpha. Mark them "(synthetic)"; emails on `example.com`.

## Checks before handing over
```
.venv\Scripts\python scripts\make_pdfs.py beta
.venv\Scripts\python scripts\validate_data.py beta
```
Both must pass. Then tell the team it's ready; don't share the contents.
