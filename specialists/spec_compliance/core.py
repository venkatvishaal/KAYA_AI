"""Spec and submittal compliance: each requirement -> ok / deviation / missing, citing both documents.

LLM: reads the spec into requirements and each submittal into stated values. Code: verifies quotes and numbers,
compares numeric values with units, and decides. Text judgments by the LLM are capped in confidence.
"""
import re
import time
from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator

from amber import project_data
from amber.schemas import Finding, SpecialistResult
from specialists.common import (Quoted, default_docs, extract, file_cite, input_hash, load_doc, locate, match_vendor,
                                number_supported, numbers_in, sum_meta, verify_quote)

VERSION = "1.2"
PART_STOPWORDS = {"with", "and", "the", "for", "per", "each", "both", "shall", "must", "than", "from", "over", "under", "that"}
MONTHS_PER = {"months": 1, "years": 12}
TEXT_JUDGMENT_CONF = 0.75
UNIT_ALIASES = {"amps": "a", "amp": "a", "ampere": "a", "amperes": "a", "volts": "v", "volt": "v", "vac": "v",
                "month": "months", "mo": "months", "yr": "years", "year": "years", "kaic": "ka", "kasym": "ka"}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: str
    spec_path: str | None = Field(default=None, description="specs/*.pdf; first spec if omitted")
    submittal_paths: list[str] | None = Field(default=None, description="submittals/*.pdf; all if omitted")


class Requirement(Quoted):
    req_id: str = Field(description='article and paragraph, e.g. "2.1.C"')
    kind: Literal["numeric", "document", "text"]
    value: float | None = Field(description="number for numeric requirements, else null")
    unit: str | None = Field(description="unit for numeric requirements, else null")
    comparison: Literal["min", "max", "equal", "none"]
    parts: list[str] = Field(default_factory=list, description=(
        "text/document requirements: each feature, component, material or certification the product must have, "
        "as a short phrase in the spec's words; [] for numeric requirements"))


class SpecExtraction(BaseModel):
    model_config = ConfigDict(extra="ignore")
    requirements: list[Requirement]


class Stated(BaseModel):
    model_config = ConfigDict(extra="ignore")
    req_id: str
    stated: bool
    page: int | None = Field(description="1-based page, null if not stated")
    quote: str | None = Field(description="exact text from that page, null if not stated")
    value: float | None = Field(description="number stated, for numeric requirements")
    unit: str | None
    complies: bool | None = Field(description="text/document requirements only; null for numeric")


class SubmittalExtraction(BaseModel):
    model_config = ConfigDict(extra="ignore")
    vendor_name: Quoted | None
    items: list[Stated] = Field(validation_alias=AliasChoices("items", "requirements", "results"))

    @model_validator(mode="before")
    @classmethod
    def _items_as_list(cls, data):
        # Models sometimes return a bare list of items (vendor name as one element), or key the items by
        # requirement id ({"2.1.C": {...}}); same content, normalize it.
        if isinstance(data, list):
            vendor = next((d.get("vendor_name") for d in data if isinstance(d, dict) and "vendor_name" in d), None)
            data = {"vendor_name": vendor, "items": [d for d in data if isinstance(d, dict) and "req_id" in d]}
        if isinstance(data, dict):
            for k in ("items", "requirements", "results"):
                if isinstance(data.get(k), dict):
                    data = {**data, k: [{"req_id": rid, **(v or {})} for rid, v in data[k].items()]}
        return data


def norm_unit(u: str | None) -> str:
    """'%' = 'percent'; only the first word counts ('months from energization' -> months)."""
    u = (u or "").casefold().replace("%", " percent ")
    u = re.sub(r"[^a-z]", "", (u.split() or [""])[0])
    return UNIT_ALIASES.get(u, u)


def part_stated(part: str, pages: list[dict]) -> bool:
    """Does the submittal mention this part anywhere? Case-, space- and hyphen-insensitive (kick-plate = Kick plate);
    any one significant word of the part is enough, so wording differences don't create false alarms."""
    text = re.sub(r"[^a-z0-9]", "", " ".join(p["text"] for p in pages).casefold())
    words = [re.sub(r"[^a-z0-9]", "", w) for w in re.split(r"[\s/,;()]+", part.casefold())]
    words = [w for w in words if len(w) >= 4 and w not in PART_STOPWORDS]
    # compare stems so word forms match ("seismically certified" ~ "Seismic certificate")
    return not words or any(w[:max(5, len(w) - 4)] in text for w in words)


# What an enclosure rating means by definition (NEMA 250 enclosure types; IEC 60529 IP code digits), so a part
# like "indoor" isn't reported missing when the submittal states "NEMA 1" (DECISIONS D27). Plain-word summaries.
NEMA_IMPLIES = {
    "1": "indoor general purpose", "2": "indoor dripping light splashing", "3": "outdoor rain sleet windblown dust",
    "3r": "outdoor rain sleet ice", "3s": "outdoor rain sleet windblown dust ice",
    "4": "indoor outdoor watertight rain splashing hose-directed water windblown dust",
    "4x": "indoor outdoor watertight rain splashing hose-directed water windblown dust corrosion-resistant",
    "5": "indoor settling dust dripping", "6": "indoor outdoor submersible temporary submersion watertight",
    "6p": "indoor outdoor submersible prolonged submersion watertight corrosion-resistant",
    "12": "indoor dust-tight drip-tight circulating dust lint fibers dripping",
    "13": "indoor dust oil-tight spraying water oil coolant",
}
IP_SOLIDS = {"5": "dust-protected dust", "6": "dust-tight dust"}
IP_WATER = {"4": "splashing water", "5": "water jets", "6": "powerful water jets", "7": "temporary immersion",
            "8": "continuous immersion submersion"}


def implied_by_ratings(pages: list[dict]) -> str:
    """Plain words implied by every NEMA type / IP code stated in the submittal, normalized like part_stated."""
    text = " ".join(p["text"] for p in pages)
    out = [NEMA_IMPLIES.get(t.casefold(), "") for t in re.findall(r"\bNEMA\s*(?:Type\s*)?(\d{1,2}[A-Za-z]?)\b", text, re.I)]
    for solid, water in re.findall(r"\bIP\s*([0-9Xx])([0-9Xx])\b", text):
        out += [IP_SOLIDS.get(solid, ""), IP_WATER.get(water, "")]
    return re.sub(r"[^a-z0-9]", "", " ".join(out).casefold())


def part_implied(part: str, implied: str) -> bool:
    """Every significant word of the part is implied by a stated rating (stricter than part_stated's any-word)."""
    words = [re.sub(r"[^a-z0-9]", "", w) for w in re.split(r"[\s/,;()]+", part.casefold())]
    words = [w for w in words if len(w) >= 4 and w not in PART_STOPWORDS]
    return bool(words) and bool(implied) and all(w[:max(5, len(w) - 4)] in implied for w in words)


def _in_months(value: float, unit: str) -> float | None:
    return value * MONTHS_PER[unit] if unit in MONTHS_PER else None


def compare(req: Requirement, st: Stated | None, pages: list[dict]) -> tuple[str, float, str]:
    """Return (status, confidence, explanation)."""
    if st is None or not st.stated:
        return "missing", 0.85, "not stated in the submittal"
    if not verify_quote(pages, st.page, st.quote):
        return "unknown", 0.2, "the submittal quote could not be found on the page"
    if req.kind == "numeric" and req.value is not None:
        got, need, unit = st.value, req.value, st.unit
        if not number_supported(st.value, st.quote):
            nums = numbers_in(st.quote)  # e.g. the model said 36 months but the quote reads "3 years": convert in code
            if len(nums) == 1 and re.search(r"\byears?\b", st.quote, re.I):
                got, unit = nums[0], "years"
            else:
                return "unknown", 0.3, "stated value not found in the quote"
        if norm_unit(unit) != norm_unit(req.unit):
            got, need = _in_months(got, norm_unit(unit)), _in_months(req.value, norm_unit(req.unit))
            if got is None or need is None:
                return "unknown", 0.4, f"units differ ({st.unit} vs {req.unit})"
        ok = {"min": got >= need, "max": got <= need, "equal": abs(got - need) < 1e-9, "none": True}[req.comparison]
        rel = {"min": ">=", "max": "<=", "equal": "=", "none": "vs"}[req.comparison]
        return ("ok" if ok else "deviation"), 0.95, f"{got:g} {unit if got == st.value else 'months'} {'meets' if ok else 'fails'} {rel} {need:g} {req.unit}"
    if st.complies is False:  # a stated contradiction outranks an omission
        return "deviation", TEXT_JUDGMENT_CONF, "statement contradicts the requirement (model judgment, both quotes cited)"
    implied = implied_by_ratings(pages)
    unstated = [p for p in req.parts if not part_stated(p, pages) and not part_implied(p, implied)]
    if unstated:  # checked in code: the model tends to pass requirements that are only partly stated
        return "missing", 0.6, f"PARTIAL: not stated anywhere in the submittal: {', '.join(unstated)}"
    if st.complies is True:
        return "ok", TEXT_JUDGMENT_CONF, "statement satisfies the requirement (model judgment, both quotes cited)"
    return "unknown", 0.5, "unclear whether the statement satisfies the requirement"


def _base(req_id: str) -> str:
    head, _, tail = req_id.rpartition("-")
    return head if head and tail.isdigit() else req_id


def run(inp: Input) -> SpecialistResult:
    started = time.monotonic()
    pd = project_data.load(inp.project)
    spec_path = inp.spec_path or default_docs(inp.project, "specs")[0]
    spec_pages = load_doc(inp.project, spec_path)
    spec, meta = extract(SpecExtraction, "spec_requirements_extract", [(spec_path, spec_pages)])
    metas = [meta]
    reqs = [r for r in spec.requirements if verify_quote(spec_pages, r.page, r.quote)]
    dropped_reqs = len(spec.requirements) - len(reqs)
    seen: dict[str, int] = {}
    for i, r in enumerate(reqs):  # the model sometimes splits one paragraph into two entries with the same id
        seen[r.req_id] = seen.get(r.req_id, 0) + 1
        if seen[r.req_id] > 1:
            reqs[i] = r.model_copy(update={"req_id": f"{r.req_id}-{seen[r.req_id]}"})
    req_list = "\n".join(f"- {r.req_id} [{r.kind}] {r.text}" + (f" ({r.comparison} {r.value:g} {r.unit})" if r.value is not None else "")
                         for r in reqs)

    findings, vendors, confs, reported = [], {}, [], set()
    for path in inp.submittal_paths or default_docs(inp.project, "submittals"):
        pages = load_doc(inp.project, path)
        sub, meta = extract(SubmittalExtraction, "submittal_extract", [(path, pages)],
                            extra=f"Spec section {spec_path}. Requirements to check:\n{req_list}")
        metas.append(meta)
        name = locate(pages, sub.vendor_name)
        vendor = match_vendor(pd.vendors, name.text) if name else None
        who = vendor.vendor_id if vendor else path
        stated = {s.req_id: s for s in sub.items}
        summary = {"path": path, "vendor_name": vendor.name if vendor else None, "ok": [], "deviation": [], "partial": [],
                   "missing": [], "unknown": []}
        for r in reqs:
            st = stated.get(r.req_id)
            status, conf, why = compare(r, st, pages)
            confs.append(conf)
            if _base(r.req_id) not in summary[status]:  # report under the spec's own id
                summary[status].append(_base(r.req_id))
            if status == "missing" and why.startswith("PARTIAL:") and _base(r.req_id) not in summary["partial"]:
                summary["partial"].append(_base(r.req_id))
            cites = [file_cite(spec_path, r.page, r.quote)]
            if status != "missing" and st and st.quote and verify_quote(pages, st.page, st.quote):
                cites.append(file_cite(path, st.page, st.quote))
            if (who, _base(r.req_id), status) in reported:
                continue
            reported.add((who, _base(r.req_id), status))
            findings.append(Finding(claim=f"{who} {_base(r.req_id)} ({r.text}): {status} - {why}",
                                    value={"vendor_id": vendor.vendor_id if vendor else None, "req_id": _base(r.req_id),
                                           "required": r.value, "stated": st.value if st else None},
                                    confidence=conf, status=status if status != "unknown" or cites else "unknown",
                                    citations=cites))
        # one status per requirement id: deviation > missing > unknown > ok (split entries share an id)
        for worse, better in (("deviation", "missing"), ("deviation", "unknown"), ("deviation", "ok"),
                              ("missing", "unknown"), ("missing", "ok"), ("unknown", "ok")):
            summary[better] = [r for r in summary[better] if r not in summary[worse]]
        # a requirement that was fully missing in another split entry is not "partial"
        summary["partial"] = [r for r in summary["partial"] if r in summary["missing"] and not any(
            f.value.get("req_id") == r and f.value.get("vendor_id") == (vendor.vendor_id if vendor else None)
            and f.status == "missing" and "PARTIAL:" not in f.claim for f in findings)]
        summary["all_comply"] = not (summary["deviation"] or summary["missing"] or summary["unknown"])
        vendors[who] = summary

    compliant = [v for v, s in vendors.items() if s["all_comply"]]
    problems = [f"{v} ({', '.join(s['deviation'] + s['missing'])})" for v, s in vendors.items()
                if s["deviation"] or s["missing"]]
    unknowns = [f"{v}: {', '.join(s['unknown'])}" for v, s in vendors.items() if s["unknown"]]
    conf = round(min(confs), 2) if confs else 0.0
    needs = unknowns + ([f"{dropped_reqs} spec requirement(s) dropped: quote not verified"] if dropped_reqs else [])
    rec = (f"Compliant: {', '.join(compliant) or 'none'}. Not compliant: {'; '.join(problems) or 'none'}.")
    return SpecialistResult(
        specialist="spec_compliance", version=VERSION, input_hash=input_hash(inp), findings=findings,
        recommendation=rec, confidence=conf, needs_human=bool(needs),
        reason_for_human="; ".join(needs) if needs else None,
        data={"spec_path": spec_path,
              "requirements": [r.model_dump() for r in reqs], "vendors": vendors},
        **sum_meta(metas, started))


def demo_input(project: str) -> Input:
    return Input(project=project)
