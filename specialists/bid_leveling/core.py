"""Bid leveling: line bids up on a common scope, price excluded scope from the package allowances,
check lead time against need-by, budget and price validity, and recommend with cited reasons.

LLM: reads each bid into BidExtraction. Code: verifies every quote and number, does all the math and the verdict.
"""
import re
import time
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from amber import project_data
from amber.schemas import Finding, SpecialistResult
from specialists.common import (Quoted, default_docs, extract, file_cite, input_hash, load_doc, locate, match_vendor,
                                number_supported, numbers_in, sum_meta, verify_quote)

VERSION = "1.1"
STOP = {"and", "the", "to", "of", "for", "by", "with", "from", "on", "in", "at", "per", "all"}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: str
    package_id: str
    bid_paths: list[str] | None = Field(default=None, description="bids/*.pdf; all bids if omitted")
    as_of: date | None = Field(default=None, description="today; defaults to the project's sim start")
    po_date: date | None = Field(default=None, description="planned PO date; defaults to as_of + 14 days")
    drawing_review_days: int = Field(default=14, ge=0, le=90)
    price_overrides: dict[str, dict] = Field(default_factory=dict, description=(
        "vendor_id -> {amount_usd, source}: revised prices received after the bid (e.g. by email)"))


class QuotedNumber(Quoted):
    value: float | None = Field(description="the number stated in the quote, as a plain number; null if none")


class LeadTime(Quoted):
    weeks: float | None = Field(description="lead time in weeks as a plain number")
    basis: Literal["after_order", "after_approved_drawings", "unknown"] = Field(
        description="after_order if counted from order/ARO; after_approved_drawings if from drawing/submittal approval")
    drawings_weeks: float | None = Field(description="weeks to produce drawings if the bid states it, else null")


class BidExtraction(BaseModel):
    """Every field is required (may be null) so the model can't silently skip one."""
    model_config = ConfigDict(extra="ignore")
    vendor_name: Quoted | None
    bid_date: Quoted | None = Field(description="proposal date; put it as yyyy-mm-dd in `text`")
    price: QuotedNumber | None = Field(description="total lump-sum price in USD; value = the number, no commas")
    inclusions: list[Quoted]
    exclusions: list[Quoted] = Field(description="one entry per distinct excluded scope item")
    lead_time: LeadTime | None
    validity: QuotedNumber | None = Field(description="price validity; value = number of days")
    warranty: Quoted | None


def _tokens(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", s.casefold().replace("-", "")) if len(w) > 2 and w not in STOP}


def map_allowance(allowances, text: str):
    """Best allowance whose significant words mostly appear in the exclusion text, else None."""
    words = _tokens(text)
    best, score = None, 0.0
    for a in allowances:
        need = _tokens(a.scope)
        s = len(need & words) / len(need) if need else 0
        if s > score:
            best, score = a, s
    return best if score >= 0.5 else None


def _line_of(pages, page_no: int, quote: str) -> tuple[int, str]:
    q = " ".join(quote.casefold().split())[:40]
    page = next(p for p in pages if p["page"] == page_no)
    for line in page["text"].splitlines():
        if q[:20] and q[:20] in " ".join(line.casefold().split()):
            return page_no, line.strip()
    return page_no, q


_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_DATE_FORMS = [
    (re.compile(r"(\d{4})-(\d{2})-(\d{2})"), lambda m: date(int(m[1]), int(m[2]), int(m[3]))),
    (re.compile(rf"\b(\d{{1,2}})\s+({_MONTHS}|[A-Z][a-z]{{2}})\.?,?\s+(\d{{4}})\b", re.I),   # 4 January 2027
     lambda m: _parse(f"{m[1]} {m[2]} {m[3]}", ("%d %B %Y", "%d %b %Y"))),
    (re.compile(rf"\b({_MONTHS}|[A-Z][a-z]{{2}})\.?\s+(\d{{1,2}}),?\s+(\d{{4}})\b", re.I),   # January 4, 2027
     lambda m: _parse(f"{m[2]} {m[1]} {m[3]}", ("%d %B %Y", "%d %b %Y"))),
]


def _parse(s: str, formats) -> date | None:
    for f in formats:
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            continue
    return None


def _date_in(q: Quoted | None) -> date | None:
    """A date in ISO or common written form, from the model's text or (preferably) the verified quote."""
    for s in ([q.text, q.quote] if q else []):
        for pattern, build in _DATE_FORMS:
            m = pattern.search(s or "")
            if m:
                try:
                    d = build(m)
                except ValueError:
                    d = None
                if d:
                    return d
    return None


def _level_one(path, pages, ex: BidExtraction, pkg, pd, po_date, as_of, review_days,
               overrides: dict | None = None) -> tuple[dict, list[Finding]]:
    overrides = overrides or {}
    ok = lambda q: q is not None and verify_quote(pages, q.page, q.quote)  # noqa: E731
    checks, findings = [], []
    name = locate(pages, ex.vendor_name)
    vendor = match_vendor(pd.vendors, name.text) if name else None
    checks.append(vendor is not None)
    vid = vendor.vendor_id if vendor else None
    who = vid or path
    if vendor is None:
        findings.append(Finding(claim=f"{path}: bidder not identified in vendors.json", confidence=0.0, status="unknown"))

    price_ok = ok(ex.price) and number_supported(ex.price.value, ex.price.quote)
    checks.append(price_ok)
    base = ex.price.value if price_ok else None
    if base is None:
        findings.append(Finding(claim=f"{who}: base price could not be verified", confidence=0.0, status="unknown"))

    override = overrides.get(vid) if vid else None
    if override and base is not None:
        findings.append(Finding(
            claim=f"{who}: price revised from USD {base:,.0f} to USD {override['amount_usd']:,.0f}",
            value={"old_usd": base, "new_usd": override["amount_usd"]}, confidence=0.9, status="ok",
            citations=[{"source_type": "email", "source_id": override.get("source") or "email", "locator": None,
                        "quote": None}]))
        base = override["amount_usd"]

    excl, dropped, cites = [], 0, []
    used, seen_lines = set(), set()
    for q in ex.exclusions:
        if not ok(q):
            dropped += 1
            continue
        line = _line_of(pages, q.page, q.quote)
        if line in seen_lines:  # the model split one clause into two items: keep the first
            continue
        seen_lines.add(line)
        a = map_allowance(pkg.allowances, f"{q.text} {q.quote}")
        c = file_cite(path, q.page, q.quote)
        cites.append(c)
        excl.append({"scope": q.text, "allowance_scope": a.scope if a else None,
                     "allowance_usd": a.amount_usd if a else None, "page": q.page, "quote": q.quote})
        if a:
            used.add(a.scope)
            findings.append(Finding(claim=f"{who} excludes {a.scope}; leveled with allowance USD {a.amount_usd:,.0f}",
                                    value={"scope": a.scope, "allowance_usd": a.amount_usd}, confidence=0.9,
                                    status="deviation", citations=[c]))
        else:
            findings.append(Finding(claim=f"{who} excludes '{q.text}' and no allowance covers it; a person must price it",
                                    value={"scope": q.text}, confidence=0.5, status="missing", citations=[c]))
    allowance_total = sum(a.amount_usd for a in pkg.allowances if a.scope in used)
    unpriced = any(e["allowance_usd"] is None for e in excl)
    leveled = base + allowance_total if base is not None and not unpriced else None

    lead_ok = ok(ex.lead_time) and number_supported(ex.lead_time.weeks, ex.lead_time.quote)
    checks.append(lead_ok)
    est = None
    if lead_ok:
        weeks, basis = ex.lead_time.weeks, ex.lead_time.basis
        if basis == "after_approved_drawings":
            page_nums = {n for p in pages for n in numbers_in(p["text"])}
            dw = ex.lead_time.drawings_weeks if ex.lead_time.drawings_weeks in page_nums else 0
            est = po_date + timedelta(days=int(dw * 7) + review_days + int(weeks * 7))
        else:
            est = po_date + timedelta(days=int(weeks * 7))
    meets = est is not None and est <= pkg.need_by
    if lead_ok:
        findings.append(Finding(
            claim=f"{who}: estimated delivery {est} ({ex.lead_time.text}, PO {po_date}) "
                  + ("meets" if meets else "misses") + f" need-by {pkg.need_by}",
            value={"est_delivery": est.isoformat(), "meets_need_by": meets}, confidence=0.85 if ex.lead_time.basis != "unknown" else 0.6,
            status="ok" if meets else "deviation", citations=[file_cite(path, ex.lead_time.page, ex.lead_time.quote)]))
    else:
        findings.append(Finding(claim=f"{who}: lead time could not be verified", confidence=0.0, status="unknown"))

    over = leveled is not None and leveled > pkg.budget_usd
    if leveled is not None:
        findings.append(Finding(
            claim=f"{who}: leveled total USD {leveled:,.0f} (base {base:,.0f} + allowances {allowance_total:,.0f})"
                  + (f", over budget by USD {leveled - pkg.budget_usd:,.0f}" if over else ", within budget"),
            value={"leveled_usd": leveled, "over_budget": over}, confidence=0.9 if not dropped else 0.75,
            status="deviation" if over else "ok", citations=[file_cite(path, ex.price.page, ex.price.quote), *cites]))

    valid_until = None
    bid_date = _date_in(ex.bid_date) if ok(ex.bid_date) else None
    if bid_date and ok(ex.validity) and number_supported(ex.validity.value, ex.validity.quote):
        valid_until = bid_date + timedelta(days=int(ex.validity.value))
        expired = valid_until < po_date
        findings.append(Finding(
            claim=f"{who}: price valid until {valid_until} ({(valid_until - as_of).days} days from {as_of})"
                  + ("; expires before the planned PO date" if expired else ""),
            value={"valid_until": valid_until.isoformat()}, confidence=0.9, status="deviation" if expired else "ok",
            citations=[file_cite(path, ex.validity.page, ex.validity.quote), file_cite(path, ex.bid_date.page, ex.bid_date.quote)]))
    checks.append(valid_until is not None)

    conf = round((sum(checks) / len(checks)) * (0.9 if dropped else 1.0), 2)
    bid = {"vendor_id": vid, "vendor_name": vendor.name if vendor else None, "path": path, "base_usd": base,
           "exclusions": excl, "leveled_usd": leveled, "lead_weeks": ex.lead_time.weeks if lead_ok else None,
           "lead_basis": ex.lead_time.basis if ex.lead_time else "unknown",
           "lead_cite": file_cite(path, ex.lead_time.page, ex.lead_time.quote) if lead_ok else None, "est_delivery": est.isoformat() if est else None, "meets_need_by": meets,
           "over_budget": over, "valid_until": valid_until.isoformat() if valid_until else None,
           "warranty": ex.warranty.text if ok(ex.warranty) else None, "confidence": conf,
           "unverified_items_dropped": dropped}
    return bid, findings


def run(inp: Input) -> SpecialistResult:
    started = time.monotonic()
    pd = project_data.load(inp.project)
    pkg = next((p for p in pd.project.packages if p.package_id == inp.package_id), None)
    if pkg is None:
        raise ValueError(f"unknown package {inp.package_id}")
    as_of = inp.as_of or pd.project.sim_start
    po_date = inp.po_date or as_of + timedelta(days=14)
    bids, findings, metas = [], [], []
    for path in inp.bid_paths or default_docs(inp.project, "bids"):
        pages = load_doc(inp.project, path)
        ex, meta = extract(BidExtraction, "bid_leveling_extract", [(path, pages)],
                           extra=f"Package being bid: {pkg.description}")
        metas.append(meta)
        bid, f = _level_one(path, pages, ex, pkg, pd, po_date, as_of, inp.drawing_review_days, inp.price_overrides)
        bids.append(bid)
        findings += f

    ok_bids = [b for b in bids if b["vendor_id"] and b["leveled_usd"] is not None and b["meets_need_by"] and not b["over_budget"]]
    best = min(ok_bids, key=lambda b: b["leveled_usd"]) if ok_bids else None
    ranked = sorted((b for b in bids if b["leveled_usd"] is not None), key=lambda b: b["leveled_usd"])
    reasons = []
    if best:
        rec = (f"Recommend {best['vendor_id']} ({best['vendor_name']}): lowest leveled total USD {best['leveled_usd']:,.0f} "
               f"among bids that meet need-by {pkg.need_by} and budget USD {pkg.budget_usd:,.0f}. "
               "Check spec compliance before award.")
        lower = [b for b in ranked if b["leveled_usd"] < best["leveled_usd"]]
        reasons = [f"{b['vendor_id']} is lower (USD {b['leveled_usd']:,.0f}) but "
                   + ("misses need-by" if not b["meets_need_by"] else "is over budget") for b in lower]
    else:
        rec = None
    needs = [f.claim for f in findings if f.status in ("missing", "unknown")]
    if best is None:
        needs.append("no bid meets need-by and budget with verified data")
    conf = min((b["confidence"] for b in bids), default=0.0)
    return SpecialistResult(
        specialist="bid_leveling", version=VERSION, input_hash=input_hash(inp), findings=findings,
        recommendation=(rec + (" " + "; ".join(reasons) + "." if reasons else "")) if rec else None,
        confidence=conf, needs_human=bool(needs) or conf < 0.7,
        reason_for_human="; ".join(needs[:5]) if needs else (None if conf >= 0.7 else "low confidence extraction"),
        data={"package_id": pkg.package_id, "budget_usd": pkg.budget_usd, "need_by": pkg.need_by.isoformat(),
              "as_of": as_of.isoformat(), "po_date": po_date.isoformat(), "bids": bids,
              "recommended_vendor_id": best["vendor_id"] if best else None},
        **sum_meta(metas, started))


def demo_input(project: str) -> Input:
    pd = project_data.load(project)
    return Input(project=project, package_id=pd.project.packages[0].package_id)
