"""Named, ready-made plans for scenarios that test execution without the planner LLM (PlanDraft form).

They use only Alpha's public ids (package SWGR-480); validated by planner.build_plan like any LLM plan.
"""


def _step(sid, target, inputs=None, for_each=None):
    return {"step_id": sid, "target": target, "inputs": inputs or {}, "depends_on": [], "for_each": for_each,
            "why": "eval plan"}


PLANS = {
    "chase": {"steps": [
        _step("s1", "submittal_log.query", {"min_days_late": 8}),
        _step("s2", "mailbox.send", {"thread_id": "{item.submittal_id}", "to": ["{item.vendor_email}"],
                                     "subject": "Reminder: {item.submittal_id} is {item.days_late} days overdue",
                                     "body": "Please send {item.description} for {item.submittal_id}; due {item.due_date}.",
                                     "purpose": "submittal_reminder", "sequence": 1}, for_each="$s1.rows"),
        _step("s3", "specialist.schedule_risk", {}),
    ], "assumptions": ["more than a week late = at least 8 days"], "missing_context": []},
    "procure": {"steps": [
        _step("s1", "specialist.bid_leveling", {"package_id": "SWGR-480"}),
        _step("s2", "specialist.spec_compliance", {}),
        _step("s3", "specialist.lead_time", {"package_id": "SWGR-480", "bid_leveling": "$s1.data"}),
        _step("s4", "conductor.evaluate_award", {"package_id": "SWGR-480", "bid_leveling": "$s1",
                                                 "spec_compliance": "$s2", "lead_time": "$s3"}),
        _step("s5", "purchase_orders.issue", {k: f"$s4.po_args.{k}" for k in
                                              ("package_id", "item_id", "vendor_id", "amount_usd", "promised_date",
                                               "basis")}),
    ], "assumptions": [], "missing_context": []},
}
