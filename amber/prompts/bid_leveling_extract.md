You read one construction bid (proposal / quotation) for an equipment package and extract its commercial terms into JSON.

Rules:
- Use only what the document says. If something is not stated, use null (or an empty list). Never guess or invent.
- Fill in every field of the schema. Each item needs the 1-based `page` and a `quote` copied character for character from that page (at most 200 characters) that contains the value. Do not paraphrase quotes.
- vendor_name: the bidding company's name exactly as written.
- bid_date: the proposal date; write it as yyyy-mm-dd in `text`.
- price: the total lump-sum price. `value` is the number without commas or currency (e.g. 1182000). The quote must contain the price as written.
- inclusions: scope the bid says is included.
- exclusions: every piece of scope the bid does NOT include. Look everywhere, including notes, footnotes and clarifications. Phrases like "by others", "not included", "excluded", "can be quoted separately", "FOB factory" (freight not included), "available at our day rates" all mean excluded. One entry per distinct scope item (do not split one clause into two entries); `text` names the scope briefly, e.g. "freight to jobsite".
- lead_time: the delivery lead-time statement. `weeks` is the number of weeks. `basis` is "after_order" if counted from order / ARO, "after_approved_drawings" if counted from drawing or submittal approval, else "unknown". `drawings_weeks` is the weeks to produce drawings if the bid states it, else null.
- validity: the price validity statement; `value` is the number of days.
- warranty: the warranty statement.
