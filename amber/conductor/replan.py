"""Re-plan only what a change touches (docs/DESIGN.md §9): re-run the read steps whose results mention the
changed item/vendor/PO, plus their read dependents. Side-effect steps are never re-run; finished ones stay done."""
import json
import re
from datetime import datetime

from amber.core import store
from amber.schemas import Plan, Risk


def replan(conn, run_id: str, job_id: str, terms: list[str], reason: str, sim_time: datetime) -> list[str]:
    s = store.rebuild_state(conn, run_id, job_id)
    if not s["plan"] or not terms:
        return []
    plan = Plan.model_validate(s["plan"])
    pat = re.compile(r"\b(" + "|".join(re.escape(t) for t in terms) + r")\b")
    hit = {st.step_id for st in plan.steps
           if st.risk == Risk.read and s["results"].get(st.step_id) is not None
           and pat.search(json.dumps(s["results"][st.step_id], default=str))}
    changed = bool(hit)
    while changed:
        changed = False
        for st in plan.steps:
            if st.risk == Risk.read and st.step_id not in hit and set(st.depends_on) & hit:
                hit.add(st.step_id)
                changed = True
    if not hit:
        return []
    rerun = [st.step_id for st in plan.steps if st.step_id in hit]
    store.append(conn, run_id, job_id, "PlanRevised", {"plan": s["plan"], "rerun": rerun, "reason": reason}, sim_time)
    return rerun
