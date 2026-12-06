"""Schedule and delivery risk: which items will really hold up the project, ranked, with a suggested action.

Pure code (no LLM): critical path float + late submittals + PO promised dates vs the schedule.
An item's delivery and award activities come from items.json (`delivery_activity`, `award_activity`); if those
aren't set, from the activity names ("deliver", "supply", "shipment"; "award", "PO", "purchase"), which is
weaker evidence: such findings get confidence 0.7 and say so (docs/DATA.md).
"""
import re
import time
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from amber import project_data
from amber.schemas import Finding, SpecialistResult
from amber.tools.schedule import cpm, offset_date
from specialists.common import input_hash, sum_meta

VERSION = "1.1"
DELIVERY = re.compile(r"deliver|supply|shipment", re.I)
AWARD = re.compile(r"award|\bPO\b|purchase", re.I)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: str
    as_of: date | None = Field(default=None, description="defaults to the project's sim start")
    late_threshold_days: int = Field(default=7, ge=0)
    submittals: list[dict] | None = Field(default=None, description="current submittal rows; project CSV if omitted")
    purchase_orders: list[dict] | None = Field(default=None, description="current PO rows; project CSV if omitted")


def _row_cite(kind: str, csv: str, key: str, locator: str) -> dict:
    return {"source_type": kind, "source_id": f"{csv}#{key}", "locator": locator, "quote": None}


def _activity(acts, by_id, explicit, pattern):
    """(activity, matched_by_name). An explicit id from items.json wins over the name convention."""
    if explicit:
        return by_id.get(explicit), False
    hit = next((a for a in acts if pattern.search(a.name)), None)
    return hit, hit is not None


def _worst(current: int | None, new: int) -> int:
    return new if current is None else max(current, new)


def run(inp: Input) -> SpecialistResult:
    started = time.monotonic()
    pd = project_data.load(inp.project)
    as_of = inp.as_of or pd.project.sim_start
    start = pd.project.sim_start
    r = cpm(pd.activities)
    subs = inp.submittals if inp.submittals is not None else [s.model_dump(mode="json") for s in pd.submittals]
    pos = inp.purchase_orders if inp.purchase_orders is not None else [p.model_dump(mode="json") for p in pd.purchase_orders]
    need_by = {i: pkg.need_by for pkg in pd.project.packages for i in pkg.item_ids}

    by_id = {a.activity_id: a for a in pd.activities}
    items, findings = [], []
    for it in pd.items:
        linked = {*it.schedule_activity_ids, it.delivery_activity, it.award_activity}
        acts = [a for a in pd.activities if a.item_id == it.item_id or a.activity_id in linked]
        by_name = False
        if not acts:
            continue
        min_float = min(r["total_float"][a.activity_id] for a in acts)
        risks, actions, cites = [], [], []
        risk_days = None

        for s in subs:
            if s["item_id"] != it.item_id or s["status"] == "approved":
                continue
            late = (as_of - date.fromisoformat(s["due_date"])).days
            if late >= inp.late_threshold_days:
                beyond = late - min_float
                risk_days = _worst(risk_days, beyond)
                cites.append(_row_cite("row", "submittal_log.csv", s["submittal_id"], f"due {s['due_date']}, {s['status']}"))
                if beyond > 0:
                    risks.append(f"{s['submittal_id']} is {late} days late and the item has {min_float} days float")
                    actions.append(f"Escalate {s['submittal_id']} with {s['vendor_id']} today and get a firm date; "
                                   "ask the PM about expediting")
                else:
                    risks.append(f"{s['submittal_id']} is {late} days late but within {min_float} days float")
                    actions.append(f"Chase {s['submittal_id']}; {min_float - late} days of float left")

        deliv, guessed = _activity(acts, by_id, it.delivery_activity, DELIVERY)
        po = next((p for p in pos if p["item_id"] == it.item_id), None)
        if po and deliv:
            by_name |= guessed
            planned = offset_date(start, r["ef"][deliv.activity_id])
            slip = (date.fromisoformat(po["promised_date"]) - planned).days
            beyond = slip - r["total_float"][deliv.activity_id]
            cites += [_row_cite("po", "purchase_orders.csv", po["po_number"], f"promised {po['promised_date']}"),
                      _row_cite("schedule", "schedule.csv", deliv.activity_id, f"planned finish {planned}")]
            if slip > 0:
                risk_days = _worst(risk_days, beyond)
                if beyond > 0:
                    risks.append(f"{po['po_number']} promises {po['promised_date']}, {slip} days after planned {planned}; "
                                 f"{beyond} days beyond float")
                    actions.append(f"Ask {po['vendor_id']} for a recovery schedule or expedite; tell the PM the finish "
                                   f"moves by about {beyond} days")
                else:
                    risks.append(f"{po['po_number']} is {slip} days after plan but within float")
        elif not po and it.item_id in need_by:
            award, guessed = _activity(acts, by_id, it.award_activity, AWARD)
            if award:
                by_name |= guessed
                order_by = offset_date(start, r["lf"][award.activity_id])
                left = (order_by - as_of).days
                cites.append(_row_cite("schedule", "schedule.csv", award.activity_id, f"late finish {order_by}"))
                risks.append(f"not ordered yet; {award.name} must finish by {order_by} ({left} days)")
                actions.append(f"Award and issue the PO by {order_by}")
                risk_days = _worst(risk_days, -left)

        if not risks:
            continue
        rd = risk_days if risk_days is not None else -min_float
        note = " (delivery/award activity matched by name; set it in items.json)" if by_name else ""
        items.append({"item_id": it.item_id, "description": it.description, "min_float_days": min_float,
                      "on_critical_path": min_float == 0, "risk_days": rd, "at_risk": rd > 0,
                      "reasons": risks, "actions": actions, **({"activity_matched_by_name": True} if by_name else {})})
        findings.append(Finding(claim=f"{it.item_id}: " + "; ".join(risks) + note, value={"risk_days": rd, "at_risk": rd > 0},
                                confidence=0.7 if by_name else 0.9, status="deviation" if rd > 0 else "ok",
                                citations=cites or [_row_cite("schedule", "schedule.csv", acts[0].activity_id, "float")]))

    items.sort(key=lambda x: -x["risk_days"])
    at_risk = [x["item_id"] for x in items if x["at_risk"]]
    return SpecialistResult(
        specialist="schedule_risk", version=VERSION, input_hash=input_hash(inp), findings=findings,
        recommendation=("Items that will hold up the project: " + ", ".join(at_risk)) if at_risk
        else "No item is slipping beyond its float.",
        confidence=0.9, needs_human=False, reason_for_human=None,
        data={"as_of": as_of.isoformat(), "finish_date": offset_date(start, r["finish_offset"]).isoformat(),
              "critical_path": r["critical_path"], "items": items},
        **sum_meta([], started))


def demo_input(project: str) -> Input:
    return Input(project=project)
