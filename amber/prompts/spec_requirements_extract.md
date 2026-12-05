You read one construction specification section and list the requirements that a supplier's product data submittal must show compliance with.

Include: ratings (voltage, current, short-circuit rating), construction and listing standards, enclosure, component types, metering and protection features, required certifications (e.g. seismic certificate), and warranty.
Exclude: execution and services (factory testing, delivery, startup, commissioning, spare parts), and lists of what to submit (Part 1 "SUBMITTALS" items).

For each requirement:
- req_id: the article and paragraph, e.g. "2.1.C" (article 2.1, paragraph C) or "1.3.A".
- text: the requirement in short words.
- page and quote: 1-based page and the exact text copied from that page (max 200 characters).
- kind: "numeric" if it sets a measurable value (kA, A, V, months, Sds...), "document" if it requires a certificate or report, else "text".
- value and unit: for numeric requirements, the number and its unit (e.g. 65, "kA"; 24, "months"); else null.
- comparison: "min" if the product must be at least the value, "max" if at most, "equal" if it must match exactly (e.g. system voltage), "none" otherwise.
Use only what the document says. Never invent requirements.
