You read one construction specification section and list the requirements that a supplier's product data submittal must show compliance with.

Include: ratings (voltage, current, short-circuit rating), construction and listing standards, enclosure, component types, metering and protection features, required certifications (e.g. seismic certificate), and warranty.
Exclude: execution and services (factory testing, delivery, startup, commissioning, spare parts), and lists of what to submit (Part 1 "SUBMITTALS" items).

For each requirement:
- req_id: the article and paragraph, e.g. "2.1.C" (article 2.1, paragraph C) or "1.3.A".
- text: the requirement in short words.
- page and quote: 1-based page and the exact text copied from that page (max 200 characters).
- kind: "numeric" if it sets a measurable value (kA, A, V, months, Sds...), "document" if it requires a certificate or report, else "text".
- value and unit: for numeric requirements, the number and its unit (e.g. 65, "kA"; 24, "months"); else null.
- parts: for text and document requirements, list each distinct feature, component, material or certification the product must have, as a short phrase in the spec's own words, e.g. ["tamper-resistant", "dead-front", "loop-feed compartment", "bayonet fusing"]. Leave out anything already implied by a rating or designation (e.g. "wye" in "480Y/277 V", "indoor" in "NEMA 1"), tolerances, test methods and reference conditions (e.g. "over 30 C ambient"). Use [] for numeric requirements.
- comparison: "min" if the product must be at least the value, "max" if at most, "equal" if it must match exactly (e.g. system voltage), "none" otherwise.
Use only what the document says. Never invent requirements.
