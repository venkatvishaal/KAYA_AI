# Data Sources

All project data in `data/` is **synthetic**, written by the team for this hackathon. No confidential or client data is used. Company names, people, model numbers, certificate numbers, prices and dates are invented and marked "(synthetic)" where they appear in documents. Emails use the reserved `example.com` domain.

## What the synthetic data is modelled on
These are public, well-known references. We used them only for realistic field names, section numbering and typical values; no text was copied. No web pages were fetched while building Project Alpha.

| Topic | Reference | How it's used |
|---|---|---|
| Spec section numbering | CSI MasterFormat (MasterFormat® is a trademark of CSI) | Six-digit section numbers in Divisions 23 (HVAC) and 26 (electrical); 26 23 00 is used for the low-voltage switchgear spec. Other item section numbers in `items.json` are for realism only and not checked against the current MasterFormat edition |
| Switchgear listing and construction | UL 1558 and IEEE C37.20.1 (standard titles only) | Named as requirements in the spec and product data |
| Short-circuit rating, bus ampacity, voltage | Common values for 480 V data-center switchgear | 65 kA required vs 50 kA offered (planted deviation) |
| Seismic certification | Shake-table certification as typically required by building codes in seismic areas | Planted "missing certificate" in one submittal |
| Bid structure | Typical subcontractor proposal format (scope, price, inclusions, exclusions, lead time, validity, payment) | Planted exclusions and validity limits |
| Schedule | Critical Path Method, finish-to-start links, calendar days | `schedule.csv` |

## Values that are team estimates
- Package budget and allowances in `alpha/project.json` (basis given in each allowance).
- Lead times in bids (10–20 weeks) and PO promised dates.

## Adding a source later
If a public web page is used (e.g. for lead-time ranges in phase 4), add a row with the URL, the date you accessed it and what was taken from it. Paraphrase; don't copy.
