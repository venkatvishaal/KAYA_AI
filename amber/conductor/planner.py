"""Plain-English job -> validated Plan. One LLM call (cached); everything else is checked in code."""
import json
import re
from datetime import datetime

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, ValidationError, field_validator

from amber import config, tools
from amber.conductor import refs, registry
from amber.project_data import ProjectData
from amber.schemas import Plan, Step
from specialists.common import extract


class DraftStep(BaseModel):
    """Lenient on shape (models drop empty fields or say "id"); build_plan() still validates every step in code."""
    model_config = ConfigDict(extra="ignore")
    step_id: str = Field(validation_alias=AliasChoices("step_id", "id"))
    target: str
    inputs: dict = Field(default_factory=dict, description="parameters for the target; may contain $step references")
    depends_on: list[str] = []
    for_each: str | None = Field(default=None, description='"$<step>.<list>" to run once per item, else null')
    why: str = ""


class PlanDraft(BaseModel):
    model_config = ConfigDict(extra="ignore")
    steps: list[DraftStep]
    assumptions: list[str] = []      # an omitted list simply means none
    missing_context: list[str] = []

    @field_validator("assumptions", "missing_context", mode="before")
    @classmethod
    def _as_list(cls, v):
        # Small models sometimes return {"assumption": "detail"} or a single string; keep the content as text.
        if isinstance(v, dict):
            return [f"{k}: {x}" for k, x in v.items()]
        if isinstance(v, str):
            return [v]
        return v or []


class PlanError(ValueError):
    pass


SEND_OK = re.compile(r"\b(you may|you can|feel free to|go ahead and|ok to|okay to|allowed to|please)\s+"
                     r"(send|e-?mail|chase|remind|reply)", re.I)


def permissions(job_text: str) -> dict:
    """Permissions granted by the job text itself, checked in code (not by the LLM)."""
    return {"may_send_email": bool(SEND_OK.search(job_text))}


def _params(schema: dict) -> str:
    props, req = schema.get("properties", {}), set(schema.get("required", []))
    out = []
    for name, p in props.items():
        typ = p.get("type") or "/".join(x.get("type", "?") for x in p.get("anyOf", []) if isinstance(x, dict)) or "object"
        if "enum" in p:
            typ = "|".join(map(str, p["enum"]))
        desc = f" - {p['description']}" if p.get("description") else ""
        out.append(f"{name}: {typ}{' (required)' if name in req else ''}{desc}")
    return "; ".join(out) or "no inputs"


def capability_text() -> str:
    return "\n".join(f"- {c['name']} [{c['risk']}]: {c['description']} Inputs: {_params(c['input_schema'])}"
                     for c in registry.capabilities())


def project_summary(data: ProjectData, sim_time: datetime) -> str:
    p = data.project
    lines = [f"Project: {p.name} (id {p.project_id}). Today (simulated): {sim_time:%Y-%m-%d %A %H:%M}."]
    for pkg in p.packages:
        lines.append(f"Package {pkg.package_id}: {pkg.description}; items {', '.join(pkg.item_ids)}; "
                     f"budget USD {pkg.budget_usd:,.0f}; need-by {pkg.need_by}.")
    lines.append("Items: " + "; ".join(f"{i.item_id} ({i.description}; aliases {', '.join(i.aliases)})" for i in data.items))
    lines.append("Vendors: " + "; ".join(f"{v.vendor_id} {v.name} [{', '.join(v.trades)}]" for v in data.vendors))
    lines.append("People: " + "; ".join(f"{x.person_id} {x.role}" for x in data.people))
    lines.append("Documents: " + ", ".join(str(d.relative_to(data.root)).replace("\\", "/") for d in data.documents()))
    lines.append("Submittal ids: " + ", ".join(s.submittal_id for s in data.submittals))
    return "\n".join(lines)


def _correct_target(target: str) -> str | None:
    """Map a slightly wrong name (e.g. 'schedule.schedule_risk') to the one capability with the same last part."""
    last = target.split(".")[-1]
    hits = [c["name"] for c in registry.capabilities() if c["name"].split(".")[-1] == last]
    return hits[0] if len(hits) == 1 else None


def build_plan(job_id: str, job_text: str, draft: PlanDraft) -> Plan:
    if len(draft.steps) > config.JOB_MAX_STEPS:
        raise PlanError(f"plan has {len(draft.steps)} steps; limit is {config.JOB_MAX_STEPS}")
    seen: list[str] = []
    steps = []
    notes = []
    for d in draft.steps:
        if d.step_id in seen:
            raise PlanError(f"duplicate step id {d.step_id}")
        try:
            kind, risk = registry.lookup(d.target)
        except KeyError:
            fixed = _correct_target(d.target)
            if fixed is None:
                raise PlanError(f"step {d.step_id}: unknown capability {d.target!r}") from None
            notes.append(f"step {d.step_id}: corrected capability name {d.target!r} to {fixed!r}")
            d = d.model_copy(update={"target": fixed})
            kind, risk = registry.lookup(fixed)
        inputs = {k: v for k, v in d.inputs.items() if not (kind == "specialist" and k == "project")}
        used = refs.step_refs(inputs) | (refs.step_refs(d.for_each) if d.for_each else set())
        if d.for_each and not refs.REF.match(d.for_each):
            raise PlanError(f"step {d.step_id}: for_each must be a $step reference")
        bad = (used | set(d.depends_on)) - set(seen)
        if bad:
            raise PlanError(f"step {d.step_id} refers to steps that don't come before it: {sorted(bad)}")
        if kind == "tool" and not used and not refs.ITEM.search(json.dumps(inputs)):
            try:  # static inputs can be checked now
                tools.get(d.target).input_model.model_validate(inputs)
            except ValidationError as e:
                raise PlanError(f"step {d.step_id}: bad inputs for {d.target}: {e.errors()[:2]}") from None
        steps.append(Step(step_id=d.step_id, kind=kind, target=d.target, inputs=inputs, risk=risk,
                          depends_on=sorted(used | set(d.depends_on)), for_each=d.for_each, why=d.why[:300]))
        seen.append(d.step_id)
    return Plan(job_id=job_id, goal=job_text, steps=steps, assumptions=(draft.assumptions + notes)[:12],
                missing_context=draft.missing_context[:10])


def plan(job_id: str, job_text: str, data: ProjectData, sim_time: datetime) -> tuple[Plan, dict]:
    """One LLM call; if the plan fails validation, one repair call that includes the error."""
    user = (f"Capabilities:\n{capability_text()}\n\nProject summary:\n{project_summary(data, sim_time)}\n\n"
            f"<job>\n{job_text[:4000]}\n</job>")
    draft, meta = extract(PlanDraft, "planner", [], extra=user, skip_models=config.PLANNER_SKIP_MODELS)
    try:
        return build_plan(job_id, job_text, draft), meta
    except PlanError as e:
        retry = (user + f"\n\nYour previous plan was rejected by validation: {e}\n"
                 f"Previous plan: {draft.model_dump_json()[:6000]}\nReturn a corrected plan.")
        draft, meta2 = extract(PlanDraft, "planner", [], extra=retry, skip_models=config.PLANNER_SKIP_MODELS)
        return build_plan(job_id, job_text, draft), {**meta2, "repaired": True}
