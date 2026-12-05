"""Missing-context check in code: does the plan only refer to things that exist? Gaps become questions."""
from amber.conductor import refs
from amber.project_data import ProjectData
from amber.schemas import Plan

ID_FIELDS = {
    "package_id": lambda d: {p.package_id for p in d.project.packages},
    "item_id": lambda d: {i.item_id for i in d.items},
    "vendor_id": lambda d: {v.vendor_id for v in d.vendors},
    "submittal_id": lambda d: {s.submittal_id for s in d.submittals},
}
PATH_FIELDS = ("path", "spec_path")
PATH_LIST_FIELDS = ("bid_paths", "submittal_paths")


def _is_static(v) -> bool:
    return isinstance(v, str) and not refs.REF.match(v) and not refs.ITEM.search(v)


def missing_context(plan: Plan, data: ProjectData) -> list[str]:
    """Questions for a person. Empty list = the plan can start."""
    qs = [f"Planner needs: {m}" for m in plan.missing_context]
    docs = {str(p.relative_to(data.root)).replace("\\", "/") for p in data.documents()}
    for st in plan.steps:
        for key, values in ID_FIELDS.items():
            v = st.inputs.get(key)
            if _is_static(v) and v not in values(data):
                qs.append(f"Step {st.step_id} ({st.target}) refers to unknown {key} '{v}'. Which one did you mean?")
        for key in PATH_FIELDS:
            v = st.inputs.get(key)
            if _is_static(v) and v not in docs:
                qs.append(f"Step {st.step_id} needs document '{v}', which isn't in the project.")
        for key in PATH_LIST_FIELDS:
            for v in st.inputs.get(key) or []:
                if _is_static(v) and v not in docs:
                    qs.append(f"Step {st.step_id} needs document '{v}', which isn't in the project.")
        pkg = st.inputs.get("package_id")
        if _is_static(pkg):
            p = next((p for p in data.project.packages if p.package_id == pkg), None)
            if p and (not p.budget_usd or not p.need_by):
                qs.append(f"Package {pkg} has no budget or need-by date. What are they?")
    if not plan.steps and not qs:
        qs.append("I couldn't turn this job into steps with the tools I have. Can you say more about what you need?")
    return qs
