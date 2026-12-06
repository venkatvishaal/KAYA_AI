import pytest
from pydantic import ValidationError

from amber import project_data
from amber.schemas import (Citation, Finding, Plan, Report, SpecialistResult, Step, Risk,
                           SimEvent, SubmittalRow)
from scripts import validate_data


def test_finding_round_trip():
    f = Finding(claim="SCCR is 50 kA", value="50 kA", confidence=0.9, status="deviation",
                citations=[Citation(source_type="file", source_id="submittals/V2.pdf", locator="p.1",
                                    quote="Short-circuit current rating: 50 kA symmetrical at 480 V")])
    assert Finding.model_validate_json(f.model_dump_json()) == f


def test_finding_without_citation_rejected_unless_unknown():
    with pytest.raises(ValidationError):
        Finding(claim="x", confidence=0.9, status="ok")
    Finding(claim="not found", confidence=0.1, status="unknown")


def test_unknown_fields_rejected():
    with pytest.raises(ValidationError):
        Citation(source_type="file", source_id="a", extra_field=1)


def test_confidence_bounds():
    with pytest.raises(ValidationError):
        Finding(claim="x", confidence=1.5, status="unknown")


def test_plan_and_report_round_trip():
    plan = Plan(job_id="J1", goal="g", steps=[Step(step_id="s1", kind="tool", target="mailbox.send", risk=Risk.external)])
    assert Plan.model_validate_json(plan.model_dump_json()) == plan
    r = Report(job_id="J1", summary="done")
    assert Report.model_validate_json(r.model_dump_json()) == r
    SpecialistResult(specialist="bid_leveling", version="0", input_hash="h", findings=[], confidence=0.5,
                     needs_human=True, model="m")


def test_sim_event_time_format():
    SimEvent(at="day 2 10:00", type="restart")
    with pytest.raises(ValidationError):
        SimEvent(at="2026-12-08", type="restart")


def test_bad_submittal_status_rejected():
    with pytest.raises(ValidationError):
        SubmittalRow(submittal_id="S", item_id="I", vendor_id="V", description="d", status="lost",
                     sent_date=None, due_date="2026-12-01", last_contact=None)


def test_alpha_loads_and_validates():
    pd = project_data.load("alpha")
    assert len(pd.items) == 6 and len(pd.vendors) == 8 and len(pd.documents()) == 9
    assert validate_data.check("alpha") == []


def test_all_alpha_event_streams_load():
    for name in ["standard_week", "late_reply", "tool_failures", "restart_mid_send",
                 "price_change", "approver_leave", "injection"]:
        assert project_data.load_events("alpha", name)


@pytest.mark.parametrize("bad", ["../alpha", "alpha/..", "C:\\x", "ALPHA"])
def test_project_name_path_traversal_blocked(bad):
    with pytest.raises(ValueError):
        project_data.project_dir(bad)


def test_event_stream_name_traversal_blocked():
    with pytest.raises(ValueError):
        project_data.load_events("alpha", "../people.json")


def test_new_project_template_is_valid():
    import shutil
    from amber import config
    from amber.__main__ import _new_project
    dest = config.ROOT / "data" / "pytest_newproj"
    shutil.rmtree(dest, ignore_errors=True)
    try:
        assert _new_project("pytest_newproj") == 0 and validate_data.check("pytest_newproj") == []
        assert project_data.load("pytest_newproj").project.project_id == "pytest_newproj"
        assert _new_project("pytest_newproj") == 1 and _new_project("../evil") == 1
    finally:
        shutil.rmtree(dest, ignore_errors=True)
