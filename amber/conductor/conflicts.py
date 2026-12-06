"""Conflict rules between specialists (docs/DESIGN.md §6). Plain code over their structured data, no LLM.

Blocking (vendor can't be awarded): C1 non-compliant, C2 late (P50 after need-by), C3 over budget.
Escalated to a person with the approval: C4 scope with no owner, C5 specialists disagree, warnings.
"""
from datetime import date, timedelta

C1, C2, C3, C4, C5 = ("C1_award_noncompliant", "C2_late_delivery", "C3_over_budget", "C4_scope_gap",
                      "C5_specialist_disagree")


def _vendor_findings(result: dict | None, vendor_id: str, statuses=("deviation", "missing")) -> list[dict]:
    out = []
    for f in (result or {}).get("findings", []):
        v = f.get("value") if isinstance(f.get("value"), dict) else {}
        if f["status"] in statuses and (v.get("vendor_id") == vendor_id or f["claim"].startswith(f"{vendor_id} ")
                                        or f["claim"].startswith(f"{vendor_id}:")):
            out.append(f)
    return out


def evaluate_award(package, bid_result: dict, spec_result: dict, lead_result: dict | None = None,
                   as_of: date | None = None) -> dict:
    bids = bid_result["data"]["bids"]
    comp = spec_result["data"]["vendors"]
    lead = {v["vendor_id"]: v for v in (lead_result or {}).get("data", {}).get("vendors", [])}
    po_date = date.fromisoformat(bid_result["data"]["po_date"])
    as_of = as_of or date.fromisoformat(bid_result["data"]["as_of"])
    need_by = package.need_by

    candidates = []
    for b in sorted(bids, key=lambda b: (b["leveled_usd"] is None, b["leveled_usd"] or 0)):
        vid, block, esc, warn = b["vendor_id"], [], [], []
        if not vid or b["leveled_usd"] is None:
            candidates.append({"vendor_id": vid, "path": b["path"], "leveled_usd": None,
                               "blocking": ["not leveled: vendor, price or an exclusion could not be verified"],
                               "escalate": [], "warnings": [], "findings": []})
            continue
        c = comp.get(vid)
        if c is None:
            block.append(f"{C1}: no compliance check for {vid}")
        elif c["deviation"] or set(c["missing"]) - set(c.get("partial", [])):
            hard_missing = [r for r in c["missing"] if r not in c.get("partial", [])]
            parts = ([f"deviates on {', '.join(c['deviation'])}"] if c["deviation"] else []) + \
                    ([f"missing {', '.join(hard_missing)}"] if hard_missing else [])
            block.append(f"{C1}: submittal {' and '.join(parts)}")
        if c is not None and c.get("partial") and not block:
            # a keyword gap is weaker evidence than a contradiction: the approver decides, it doesn't block
            esc.append(f"C1_partial: {vid}'s submittal doesn't mention every listed part of {', '.join(c['partial'])}; "
                       "confirm with the vendor before award")
        if c is not None and c["unknown"]:
            esc.append(f"compliance unclear on {', '.join(c['unknown'])}")
        if not b["meets_need_by"]:
            block.append(f"{C2}: estimated delivery {b['est_delivery']} is after need-by {need_by}")
        if b["over_budget"]:
            block.append(f"{C3}: leveled USD {b['leveled_usd']:,.0f} exceeds budget USD {package.budget_usd:,.0f} "
                         f"by USD {b['leveled_usd'] - package.budget_usd:,.0f}")
        for e in b["exclusions"]:
            esc.append(f"{C4}: '{e.get('allowance_scope') or e['scope']}' is excluded by {vid}"
                       + (f" (budgeted at allowance USD {e['allowance_usd']:,.0f})" if e.get("allowance_usd") else "")
                       + "; decide who provides it")
        lv = lead.get(vid)
        if lv and b["est_delivery"] and lv["p50"] != b["est_delivery"]:
            esc.append(f"{C5}: bid_leveling delivery {b['est_delivery']} vs lead_time P50 {lv['p50']}")
        if lv and date.fromisoformat(lv["p80"]) > need_by:
            warn.append(f"P80 delivery {lv['p80']} is after need-by {need_by} (tight)")
        if b["valid_until"] and date.fromisoformat(b["valid_until"]) < po_date + timedelta(days=14):
            warn.append(f"price valid only until {b['valid_until']}")
        candidates.append({"vendor_id": vid, "path": b["path"], "leveled_usd": b["leveled_usd"],
                           "base_usd": b["base_usd"], "est_delivery": b["est_delivery"], "blocking": block,
                           "escalate": esc, "warnings": warn,
                           "findings": _vendor_findings(bid_result, vid) + _vendor_findings(spec_result, vid)})

    chosen = next((c for c in candidates if not c["blocking"]), None)
    recommended = bid_result["data"].get("recommended_vendor_id")
    escalations = []
    for c in candidates:
        if c["vendor_id"] == recommended and c is not chosen and c["blocking"]:
            escalations.append({"rule_id": c["blocking"][0].split(":")[0], "vendor_id": c["vendor_id"],
                                "message": f"bid_leveling recommended {recommended}, but " + "; ".join(c["blocking"]),
                                "findings": c["findings"]})
    if chosen:
        for msg in chosen["escalate"]:
            escalations.append({"rule_id": msg.split(":")[0] if msg.startswith("C") else "needs_human",
                                "vendor_id": chosen["vendor_id"], "message": msg, "findings": chosen["findings"]})

    po_args = None
    if chosen:
        po_args = {"package_id": package.package_id, "item_id": package.item_ids[0], "vendor_id": chosen["vendor_id"],
                   "amount_usd": chosen["base_usd"], "promised_date": chosen["est_delivery"],
                   "basis": (f"Lowest leveled acceptable bid (USD {chosen['leveled_usd']:,.0f}); "
                             + "; ".join(f"{c['vendor_id']} rejected: {c['blocking'][0]}" for c in candidates
                                         if c["blocking"] and c["vendor_id"])
                             )[:500]}
    lines = [f"{c['vendor_id'] or c['path']}: " + ("; ".join(c["blocking"]) if c["blocking"] else "acceptable")
             for c in candidates]
    summary = (f"Award {chosen['vendor_id']} for USD {chosen['base_usd']:,.0f} (leveled {chosen['leveled_usd']:,.0f})"
               if chosen else "No acceptable vendor; a person must decide") + ". " + " | ".join(lines)
    return {"package_id": package.package_id, "recommended_by_bid_leveling": recommended,
            "chosen_vendor_id": chosen["vendor_id"] if chosen else None, "candidates": candidates,
            "escalations": escalations, "warnings": chosen["warnings"] if chosen else [],
            "po_args": po_args, "summary": summary, "needs_human": bool(escalations) or chosen is None}
