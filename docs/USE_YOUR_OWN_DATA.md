# Use your own documents

Amber Conductor reads a project from one folder, `data/<project>/`. Alpha and Beta are examples. To try it on your own bids, specs and submittals:

## 1. Create a project folder
```
.venv\Scripts\python -m amber new-project mydata
```
This copies a blank, valid template to `data/mydata/`. Project names use lowercase letters, digits and `_`.

## 2. Fill in the project files
| File | What to put in it | Rules the agent relies on |
|---|---|---|
| `project.json` | Name, `sim_start` (a Monday, "day 1"), one package being bid: `item_ids`, `budget_usd`, `need_by`, `allowances`; `approval_limits_usd` per role | Name each allowance by the scope it prices (e.g. "freight to site"); bid exclusions are priced by matching these names. Set `synthetic` to `false` for real documents |
| `people.json` | Who approves: role, email, delegate, leave dates | Every role needs an entry in `approval_limits_usd`; a role with limit 0 never approves |
| `vendors.json` | Every bidder and supplier: id, name as written on their documents, contact email | The agent only ever emails these addresses (and people.json); bidder names are matched against `name` |
| `items.json` | Equipment items: id, description, aliases/tags people use, spec section, schedule activity ids, PO number | Aliases let it match "AHU-1", "Air Handler 1", etc. |
| `submittal_log.csv` | One row per submittal | Status one of `not_sent, awaiting_vendor, submitted, under_review, revise_resubmit, approved`; dates `YYYY-MM-DD`; the submittal id is also its email thread id |
| `purchase_orders.csv` | Existing POs | `po_number,item_id,vendor_id,amount_usd,issued,promised_date` |
| `schedule.csv` | Activities | `activity_id,name,duration_days,predecessors,item_id`; predecessors `;`-separated, finish-to-start, optional lag `A100+5`; dependency order; the delivery activity's name contains "deliver", "supply" or "shipment", the award activity's "award", "PO" or "purchase" |
| `mailbox.json` | Existing email threads (optional, `[]` is fine) | `email_id, thread_id, from_addr, to, sent_at, subject, body` |
| `events/*.yaml` | Optional simulated events (see `docs/DATA.md`) | Only for `amber sim` |

## 3. Add the documents
- `specs/` — the spec section for the package (one PDF).
- `bids/` — every bid for that package (one PDF each).
- `submittals/` — each bidder's product data (one PDF each).

PDFs must contain text (scans need OCR first). Spec requirements are read best when numbered like `2.1.C` (article.paragraph). Alternatively write Markdown in `src/specs`, `src/bids`, `src/submittals` (`---page---` starts a new page) and run `.venv\Scripts\python scripts\make_pdfs.py mydata`.

## 4. Check it
```
.venv\Scripts\python scripts\validate_data.py mydata
```
Fix anything it reports (unknown item, vendor or activity ids, missing PDFs, bad event files).

## 5. Run it
```
.venv\Scripts\python -m amber specialist bid_leveling --project mydata
.venv\Scripts\python -m amber specialist spec_compliance --project mydata
.venv\Scripts\python -m amber run --project mydata --job "Get the <package> ordered by <date> within budget"
```
Over MCP: `submit_job(job=..., project="mydata")`. In the dashboard: "New job", project `mydata`.

## Limits to know
- One package being bid per project folder: bid leveling reads every PDF in `bids/`, spec compliance the first PDF in `specs/`.
- The first run on new documents calls the free-tier model once per document (about 1-2 minutes each on the free tier); repeat runs come from the cache.
- Bid lead times must be stated in weeks, from order or from drawing approval (e.g. "12 weeks ARO", "20 weeks after approved drawings"); days, months or a fixed ship date aren't converted, and that bid is flagged for a person.
- Bid dates are read from ISO (`2027-01-04`) and common written forms (`4 January 2027`, `January 4, 2027`).
- Requirements written as long prose without article/paragraph numbers are harder to cite and compare.
