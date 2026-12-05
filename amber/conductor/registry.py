"""Everything the planner may use: tools, specialists and the conductor's own internal steps.

Risk for a step always comes from here (code), never from the LLM (SECURITY.md §2.3).
"""
import importlib

from pydantic import BaseModel, ConfigDict, Field

from amber import tools
from amber.schemas import Risk
from specialists.common import SPECIALISTS

SPECIALIST_INFO = {
    "bid_leveling": "Level all bids for a package: common scope, excluded scope priced from allowances, lead time vs "
                    "need-by, budget, price validity; recommends the lowest leveled bid that meets need-by and budget.",
    "spec_compliance": "Check supplier product data submittals against the spec, requirement by requirement "
                       "(ok / deviation / missing), citing both documents.",
    "lead_time": "P50/P80 delivery dates per bidder for a package; pass bid_leveling=$<bid_leveling step>.data.",
    "schedule_risk": "Use for any question about what could delay, hold up or threaten the schedule, a milestone or "
                     "occupancy. Ranks project items by schedule risk (late submittals, PO dates vs critical-path float) "
                     "with a suggested action each. Uses the live submittal log and POs of this run.",
}


class EvaluateAwardIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    package_id: str
    bid_leveling: dict = Field(description="$<bid_leveling step> (whole result)")
    spec_compliance: dict = Field(description="$<spec_compliance step> (whole result)")
    lead_time: dict | None = Field(default=None, description="$<lead_time step> (whole result), optional")


class DraftTextIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instruction: str = Field(max_length=2000, description="what to write, e.g. 'list RFIs to raise, one per line'")
    context: dict | list | str = Field(description="data to base it on, usually $<step> references")


INTERNAL = {
    "conductor.evaluate_award": (
        "Check the bid recommendation against compliance, need-by and budget (conflict rules C1-C5); pick the best "
        "acceptable vendor and produce po_args for purchase_orders.issue (null if none is acceptable).",
        EvaluateAwardIn),
    "conductor.draft_text": (
        "Write a short text (RFI list, summary, letter draft) from data produced by earlier steps. Output is a draft "
        "for a person to review; it never sends or changes anything.", DraftTextIn),
}


def specialist_input_model(name: str):
    return importlib.import_module(f"specialists.{name}.core").Input


def capabilities() -> list[dict]:
    caps = [{**t, "kind": "tool"} for t in tools.catalog()]
    for name in SPECIALISTS:
        schema = specialist_input_model(name).model_json_schema()
        schema.get("properties", {}).pop("project", None)  # the runner sets the project
        if "required" in schema:
            schema["required"] = [r for r in schema["required"] if r != "project"]
        caps.append({"name": f"specialist.{name}", "description": SPECIALIST_INFO[name], "risk": "read",
                     "input_schema": schema, "kind": "specialist"})
    for name, (desc, model) in INTERNAL.items():
        caps.append({"name": name, "description": desc, "risk": "read", "input_schema": model.model_json_schema(),
                     "kind": "internal"})
    return caps


def lookup(target: str) -> tuple[str, Risk]:
    """(kind, risk) for a capability name; KeyError if the planner made it up."""
    if target.startswith("specialist."):
        if target.removeprefix("specialist.") not in SPECIALISTS:
            raise KeyError(target)
        return "specialist", Risk.read
    if target in INTERNAL:
        return "internal", Risk.read
    return "tool", tools.get(target).risk
