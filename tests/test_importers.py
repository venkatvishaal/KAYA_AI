import pytest

from amber import importers


def _xer(*tables):
    lines = ["ERMHDR\t19.12\t2027-01-04"]
    for name, fields, rows in tables:
        lines += ["%T\t" + name, "%F\t" + "\t".join(fields)] + ["%R\t" + "\t".join(r) for r in rows]
    return "\n".join(lines + ["%E"])


TASK = ("TASK", ["task_id", "proj_id", "task_code", "task_name", "target_drtn_hr_cnt"],
        [["11", "1", "B200", "Pump fabrication and delivery", "640"],   # listed before its predecessor on purpose
         ["10", "1", "B100", "Pump award and PO", "80"],
         ["12", "1", "B300", "Pump install", "36"]])
PRED = ("TASKPRED", ["task_pred_id", "task_id", "pred_task_id", "pred_type", "lag_hr_cnt"],
        [["1", "11", "10", "PR_FS", "40"], ["2", "12", "11", "PR_SS", "0"]])


def test_xer_becomes_ordered_activities_with_lag_and_warnings():
    acts, warnings = importers.xer_to_activities(_xer(TASK, PRED), {"B200": "ITEM-1"})
    assert [a.activity_id for a in acts] == ["B100", "B200", "B300"]
    b200 = acts[1]
    assert (b200.duration_days, b200.predecessors, b200.item_id) == (80, ["B100+5"], "ITEM-1")
    assert acts[2].duration_days == 4 and any("PR_SS" in w for w in warnings)


def test_xer_loop_and_non_xer_rejected():
    loop = ("TASKPRED", PRED[1], [["1", "11", "10", "PR_FS", "0"], ["2", "10", "11", "PR_FS", "0"]])
    with pytest.raises(ValueError, match="loop"):
        importers.xer_to_activities(_xer(TASK, loop))
    with pytest.raises(ValueError, match="TASK"):
        importers.xer_to_activities("just,a,csv\n1,2,3")


def test_import_schedule_keeps_item_links_and_backs_up(tmp_path):
    (tmp_path / "schedule.csv").write_text("activity_id,name,duration_days,predecessors,item_id\nB200,old,1,,ITEM-1\n",
                                           encoding="utf-8")
    xer = tmp_path / "s.xer"
    xer.write_bytes(_xer(TASK, PRED).encode("cp1252"))
    msgs = importers.import_schedule(tmp_path, xer)
    text = (tmp_path / "schedule.csv").read_text(encoding="utf-8")
    assert msgs[0].startswith("3 activities") and "B200,Pump fabrication and delivery,80,B100+5,ITEM-1" in text
    assert "old" in (tmp_path / "schedule.csv.bak").read_text(encoding="utf-8")


def test_import_pos_maps_columns_and_validates(tmp_path):
    src = tmp_path / "erp.csv"
    src.write_text('PO No,Item,Supplier,Total,Order Date,Due\nPO-9,ITEM-1,V1,"$1,182,000.00",2026-12-21,15/03/2027\n',
                   encoding="utf-8")
    m = {"po_number": "PO No", "item_id": "Item", "vendor_id": "Supplier", "amount_usd": "Total",
         "issued": "Order Date", "promised_date": "Due"}
    importers.import_pos(tmp_path, src, m)
    assert "PO-9,ITEM-1,V1,1182000.0,2026-12-21,2027-03-15" in (tmp_path / "purchase_orders.csv").read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="missing promised_date"):
        importers.import_pos(tmp_path, src, {k: v for k, v in m.items() if k != "promised_date"})
    src.write_text("PO No,Item,Supplier,Total,Order Date,Due\nPO-9,ITEM-1,V1,abc,2026-12-21,2027-03-15\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 2"):
        importers.import_pos(tmp_path, src, m)
