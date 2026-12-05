"""Critical Path Method in plain Python (DECISIONS D6: schedule math is code, not LLM).

Finish-to-start links with optional lag ("A100+5"). Calendar days; date = sim_start + offset.
"""
from collections import deque
from datetime import date, timedelta

from amber.schemas import Activity
from amber.tools.base import ToolContext, ToolInput, cite, register
from amber.schemas import Risk


def _parse_pred(p: str) -> tuple[str, int]:
    pid, _, lag = p.partition("+")
    return pid.strip(), int(lag) if lag else 0


def cpm(activities: list[Activity]) -> dict:
    acts = {a.activity_id: a for a in activities}
    preds = {a.activity_id: [_parse_pred(p) for p in a.predecessors] for a in activities}
    succs: dict[str, list[tuple[str, int]]] = {a: [] for a in acts}
    for a, ps in preds.items():
        for p, lag in ps:
            if p not in acts:
                raise ValueError(f"activity {a}: unknown predecessor {p}")
            succs[p].append((a, lag))

    indeg = {a: len(ps) for a, ps in preds.items()}  # Kahn's algorithm: order + cycle detection
    queue, order = deque(a for a, n in indeg.items() if n == 0), []
    while queue:
        a = queue.popleft()
        order.append(a)
        for s, _ in succs[a]:
            indeg[s] -= 1
            if indeg[s] == 0:
                queue.append(s)
    if len(order) != len(acts):
        raise ValueError("schedule has a dependency cycle")

    es, ef = {}, {}
    for a in order:
        es[a] = max((ef[p] + lag for p, lag in preds[a]), default=0)
        ef[a] = es[a] + acts[a].duration_days
    finish = max(ef.values(), default=0)
    ls, lf = {}, {}
    for a in reversed(order):
        lf[a] = min((ls[s] - lag for s, lag in succs[a]), default=finish)
        ls[a] = lf[a] - acts[a].duration_days
    floats = {a: ls[a] - es[a] for a in order}
    critical = [a for a in order if floats[a] == 0]
    return {"order": order, "es": es, "ef": ef, "ls": ls, "lf": lf, "total_float": floats,
            "finish_offset": finish, "critical_path": critical}


def offset_date(sim_start: date, offset: int) -> date:
    return sim_start + timedelta(days=offset)


class CpmIn(ToolInput):
    pass


@register("schedule.cpm", "Critical path, project finish date and total float for every schedule activity.",
          Risk.read, CpmIn)
def tool_cpm(ctx: ToolContext, inp: CpmIn) -> dict:
    r = cpm(ctx.data.activities)
    start = ctx.data.project.sim_start
    acts = {a.activity_id: a for a in ctx.data.activities}
    return {
        "finish_offset": r["finish_offset"],
        "finish_date": offset_date(start, r["finish_offset"]).isoformat(),
        "critical_path": r["critical_path"],
        "activities": [{"activity_id": a, "name": acts[a].name, "item_id": acts[a].item_id,
                        "early_finish": offset_date(start, r["ef"][a]).isoformat(),
                        "late_finish": offset_date(start, r["lf"][a]).isoformat(),
                        "total_float_days": r["total_float"][a]} for a in r["order"]],
        "citations": [cite("schedule", "schedule.csv", "all activities; CPM computed in code")],
    }


class FloatIn(ToolInput):
    item_id: str


@register("schedule.float_for", "Schedule activities and minimum total float (days) for one item.", Risk.read, FloatIn)
def tool_float_for(ctx: ToolContext, inp: FloatIn) -> dict:
    r = cpm(ctx.data.activities)
    start = ctx.data.project.sim_start
    mine = [a for a in ctx.data.activities if a.item_id == inp.item_id]
    if not mine:
        return {"item_id": inp.item_id, "status": "unknown", "reason": "no schedule activity linked to this item",
                "citations": []}
    min_float = min(r["total_float"][a.activity_id] for a in mine)
    return {
        "item_id": inp.item_id,
        "min_total_float_days": min_float,
        "on_critical_path": min_float == 0,
        "activities": [{"activity_id": a.activity_id, "name": a.name, "total_float_days": r["total_float"][a.activity_id],
                        "late_finish": offset_date(start, r["lf"][a.activity_id]).isoformat()} for a in mine],
        "citations": [cite("schedule", f"schedule.csv#{a.activity_id}", a.name) for a in mine],
    }
