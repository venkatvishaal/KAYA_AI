"""Match the same item across systems (PO, submittal log, schedule, documents) using items.json aliases."""
import difflib
import re

from amber import config
from amber.schemas import LineItem, Risk
from amber.tools.base import ToolContext, ToolInput, cite, register


def _key(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.casefold())


def resolve(items: list[LineItem], text: str) -> tuple[LineItem | None, float, LineItem | None]:
    """Return (match, confidence, suggestion). Exact id/alias match = 1.0.
    A fuzzy hit is only a suggestion with confidence below the auto-act threshold."""
    k = _key(text)
    if not k:
        return None, 0.0, None
    names = {}
    for it in items:
        for n in [it.item_id, *it.aliases]:
            names[_key(n)] = it
    if k in names:
        return names[k], 1.0, None
    best = difflib.get_close_matches(k, list(names), n=1, cutoff=0.6)
    if best:
        ratio = difflib.SequenceMatcher(None, k, best[0]).ratio()
        return None, round(min(ratio, config.CONF_HUMAN_BELOW - 0.01), 2), names[best[0]]
    return None, 0.0, None


class ResolveIn(ToolInput):
    text: str


@register("items.resolve", "Find the project item meant by a name, tag or alias (e.g. 'MSB-1'). Returns {item: {item_id, "
          "description, aliases, spec_section, schedule_activity_ids, po_number, package}, confidence}; use $sN.item.item_id.",
          Risk.read, ResolveIn)
def tool_resolve(ctx: ToolContext, inp: ResolveIn) -> dict:
    match, conf, suggestion = resolve(ctx.data.items, inp.text[:200])
    if match:
        return {"item": match.model_dump(), "confidence": conf, "status": "ok",
                "citations": [cite("file", "items.json", match.item_id)]}
    return {"item": None, "confidence": conf, "status": "unknown",
            "suggestion": suggestion.item_id if suggestion else None,
            "needs_human": suggestion is not None, "citations": []}
