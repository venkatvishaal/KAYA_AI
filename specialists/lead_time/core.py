"""Lead time ranges: P50/P80 delivery dates per bidder, never a single number.

P50 is the bid's own lead time from the planned PO date (from bid_leveling, quotes already verified).
P80 adds a buffer because no historical delivery data exists in the project; this assumption is stated
in every finding and the result always asks a person to confirm. Pure code, no LLM.
"""
import time
from datetime import date, timedelta

from pydantic import BaseModel, ConfigDict, Field

from amber import project_data
from amber.schemas import Finding, SpecialistResult
from specialists.common import input_hash, sum_meta

VERSION = "1.1"
P80_BUFFER = 0.25          # shortcut: rule-of-thumb share of the quoted lead time; replace with history when available
LONG_LEAD_WEEKS = 16


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: str
    package_id: str
    bid_leveling: dict | None = Field(default=None, description="`data` from a bid_leveling result; run it if omitted")


def run(inp: Input) -> SpecialistResult:
    started = time.monotonic()
    pd = project_data.load(inp.project)
    pkg = next(p for p in pd.project.packages if p.package_id == inp.package_id)
    data, metas = inp.bid_leveling, []
    if data is None:
        from specialists.bid_leveling import core as bl
        res = bl.run(bl.Input(project=inp.project, package_id=inp.package_id))
        data = res.data
        metas.append({"model": res.model, "cost_usd": res.cost_usd})
    po_date = date.fromisoformat(data["po_date"])

    findings, rows = [], []
    for b in data["bids"]:
        if not b.get("est_delivery") or not b.get("vendor_id"):
            findings.append(Finding(claim=f"{b.get('vendor_id') or b['path']}: no verified lead time", confidence=0.0,
                                    status="unknown"))
            continue
        p50 = date.fromisoformat(b["est_delivery"])
        p80 = p50 + timedelta(days=round((p50 - po_date).days * P80_BUFFER))
        drivers = []
        if b["lead_basis"] == "after_approved_drawings":
            drivers.append("clock starts after drawing approval, so review time adds directly to delivery")
        if b["lead_basis"] == "unknown":
            drivers.append("bid doesn't say when the lead time starts")
        if (b.get("lead_weeks") or 0) > LONG_LEAD_WEEKS:
            drivers.append(f"long lead ({b['lead_weeks']:g} weeks)")
        if b.get("valid_until") and date.fromisoformat(b["valid_until"]) < po_date + timedelta(days=14):
            drivers.append(f"price validity ends {b['valid_until']}; a late PO may mean a requote")
        verdict = "both P50 and P80 meet" if p80 <= pkg.need_by else ("P50 meets but P80 misses" if p50 <= pkg.need_by else "misses")
        rows.append({"vendor_id": b["vendor_id"], "p50": p50.isoformat(), "p80": p80.isoformat(),
                     "need_by": pkg.need_by.isoformat(), "verdict": verdict, "drivers": drivers})
        # bid_leveling already verified this quote on the page; older results without it fall back to the file
        quote_cites = [b.get("lead_cite") or {"source_type": "file", "source_id": b["path"], "locator": None, "quote": None}]
        findings.append(Finding(
            claim=f"{b['vendor_id']}: delivery P50 {p50}, P80 {p80} ({verdict} need-by {pkg.need_by}). "
                  f"P80 assumes +{int(P80_BUFFER * 100)}% of the quoted lead time (no delivery history).",
            value=rows[-1], confidence=0.6, status="ok" if p80 <= pkg.need_by else "deviation", citations=quote_cites))

    return SpecialistResult(
        specialist="lead_time", version=VERSION, input_hash=input_hash(inp), findings=findings,
        recommendation="; ".join(f"{r['vendor_id']} {r['p50']}..{r['p80']} ({r['verdict']})" for r in rows) or None,
        confidence=0.6, needs_human=True,
        reason_for_human=f"P80 uses a {int(P80_BUFFER * 100)}% buffer assumption; confirm with vendors or history",
        data={"package_id": pkg.package_id, "po_date": po_date.isoformat(), "vendors": rows},
        **sum_meta(metas, started))


def demo_input(project: str) -> Input:
    pd = project_data.load(project)
    return Input(project=project, package_id=pd.project.packages[0].package_id)
