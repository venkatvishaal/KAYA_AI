# Data

All data is synthetic or public. No confidential client data. Every file in `data/` is listed here with how it was made.

## Projects
| Project | Use | Folder |
|---|---|---|
| **Project Alpha** | Development and demo. Data center, 480 V switchgear package, need-by 2027-03-15 | `data/alpha/` |
| **Project Beta** | **Held out.** Built by a different team member, never seen while writing prompts or code. Different equipment (e.g. 2.5 MVA transformer, chillers), different vendors, different formats | `data/beta/` |

Keeping Beta unseen is how we prove the agent works on new inputs, which is how judges test.

## Files per project
| File | Format | Contents |
|---|---|---|
| `project.json` | JSON | Name, budget per package, need-by dates, approval limits |
| `people.json` | JSON | PM, approvers, delegates, leave dates. Synthetic names only |
| `vendors.json` | JSON | Synthetic vendors with clearly fake names (e.g. "Northwind Electrical Supply (synthetic)") and fake contact emails on `example.com` |
| `items.json` | JSON | `LineItem` list with aliases across systems (see DESIGN.md §1) |
| `specs/*.pdf` | PDF | Spec sections in CSI MasterFormat style (e.g. 26 24 13 Switchboards). Written by us, modelled on public guide specs |
| `bids/*.pdf` | PDF | 3–8 bids per package with different scopes, exclusions and conditions hidden in prose |
| `submittals/*.pdf` | PDF | Product data sheets with planted deviations |
| `submittal_log.csv` | CSV | id, item_id, vendor, status, sent_date, due_date, last_contact |
| `purchase_orders.csv` | CSV | po_number, item_id, vendor, amount, issued, promised_date |
| `schedule.xml` | MS Project XML (or `schedule.csv` fallback) | Activities, durations, predecessors, linked `item_id` |
| `mailbox.json` | JSON | Seed emails (threads with vendors) |
| `events/*.yaml` | YAML | Scripted event streams for the simulator (see below) |
| `ground_truth/*.json` | JSON | Correct answers for evaluation, never read by the agent |

## Planted problems (Alpha)
Each one is in `ground_truth/` so the evaluation can score it.
- A bid excludes "factory witness testing" in a footnote.
- A bid's price is valid 30 days only; the event stream makes it expire.
- A submittal lists a 50 kA short-circuit rating where the spec requires 65 kA.
- A submittal omits the seismic certification the spec requires.
- Two submittals are more than a week late; one is on the critical path, one has 20 days float.
- The cheapest bid has the longest lead time and misses the need-by date.
- The approver is on leave days 5–9 of the simulation.

## Event streams (`events/*.yaml`)
```yaml
- at: "day 2 10:00"
  type: vendor_reply
  from: sales@northwind.example.com
  thread: SUB-014
  body_file: replies/sub014_reply.txt
- at: "day 3 09:00"
  type: tool_failure
  tool: mailbox.send
  times: 2
- at: "day 4 12:00"
  type: restart
- at: "day 6 15:00"
  type: date_slip
  item_id: ALPHA-SWGR-480-01
  new_promised_date: "2027-03-29"
```

## Making the PDFs
Write the text in Markdown, convert with `reportlab` or `fpdf2` (free). Keep the Markdown source in `data/<project>/src/` so the data is reviewable.

## Public sources to model on (cite them in the README)
- CSI MasterFormat section numbering (public list).
- Public guide specs from manufacturers' websites, for realistic field names and values. Paraphrase; don't copy text.
- Public lead-time commentary (industry news) for realistic ranges. Record the URL and date in `data/sources.md`.
