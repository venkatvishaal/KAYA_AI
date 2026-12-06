"""Bring real project files into a project folder (README "Connecting real systems").

- Primavera P6 `.xer` export -> schedule.csv (activities, durations, finish-to-start links with lag).
- Any PO export in CSV, with a column mapping -> purchase_orders.csv.
Both validate every row with the same models the agent loads, and keep the previous file as `<name>.bak`.
"""
import csv
import io
import shutil
from datetime import date, datetime
from pathlib import Path

from amber.schemas import Activity, PurchaseOrderRow

MAX_BYTES = 20 * 1024 * 1024
HOURS_PER_DAY = 8  # shortcut: P6 durations are hours on the activity's calendar; 8 h/day is the P6 default calendar


def _read_text(path: Path) -> str:
    if path.stat().st_size > MAX_BYTES:
        raise ValueError(f"{path.name} is larger than 20 MB")
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252")  # P6 writes XER in the Windows code page by default


def parse_xer(text: str) -> dict[str, list[dict]]:
    """XER: %T starts a table, %F lists its fields, %R is one row, all tab-separated."""
    tables: dict[str, list[dict]] = {}
    table, fields = None, []
    for line in text.splitlines():
        parts = line.split("\t")
        if parts[0] == "%T":
            table, fields = parts[1].strip(), []
            tables[table] = []
        elif parts[0] == "%F":
            fields = [f.strip() for f in parts[1:]]
        elif parts[0] == "%R" and table:
            tables[table].append(dict(zip(fields, parts[1:])))
    return tables


def xer_to_activities(text: str, keep_items: dict[str, str] | None = None) -> tuple[list[Activity], list[str]]:
    """Activities in dependency order, plus warnings for anything simplified."""
    t = parse_xer(text)
    tasks, warnings = t.get("TASK", []), []
    if not tasks:
        raise ValueError("no TASK table found; is this a P6 .xer export?")
    code = {r["task_id"]: r["task_code"].strip() for r in tasks}
    preds: dict[str, list[str]] = {c: [] for c in code.values()}
    for r in t.get("TASKPRED", []):
        succ, pred = code.get(r.get("task_id")), code.get(r.get("pred_task_id"))
        if not succ or not pred:
            warnings.append(f"link {r.get('pred_task_id')} -> {r.get('task_id')} points outside the exported activities; skipped")
            continue
        if r.get("pred_type", "PR_FS") != "PR_FS":
            warnings.append(f"{pred} -> {succ} is {r.get('pred_type')}; imported as finish-to-start")
        lag = round(float(r.get("lag_hr_cnt") or 0) / HOURS_PER_DAY)
        preds[succ].append(pred + (f"+{lag}" if lag > 0 else ""))
    keep_items = keep_items or {}
    by_code = {}
    for r in tasks:
        c = code[r["task_id"]]
        hours = float(r.get("target_drtn_hr_cnt") or r.get("remain_drtn_hr_cnt") or 0)
        by_code[c] = Activity(activity_id=c, name=(r.get("task_name") or c).strip()[:200],
                              duration_days=max(0, round(hours / HOURS_PER_DAY)), predecessors=preds[c],
                              item_id=keep_items.get(c))
    order, state = [], {}

    def visit(c: str) -> None:  # depth-first topological sort; schedule.csv must list predecessors first
        if state.get(c) == 2:
            return
        if state.get(c) == 1:
            raise ValueError(f"the schedule has a loop through {c}")
        state[c] = 1
        for p in by_code[c].predecessors:
            visit(p.split("+")[0])
        state[c] = 2
        order.append(by_code[c])

    for c in by_code:
        visit(c)
    return order, warnings


def _backup_and_write(dest: Path, header: list[str], rows: list[list]) -> None:
    if dest.exists():
        shutil.copyfile(dest, dest.with_name(dest.name + ".bak"))
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    dest.write_text(buf.getvalue(), encoding="utf-8")


def import_schedule(project_root: Path, xer: Path) -> list[str]:
    """Write <project>/schedule.csv from a P6 export; item links in the old schedule.csv are kept by activity id."""
    dest = project_root / "schedule.csv"
    old = {}
    if dest.exists():
        old = {r["activity_id"]: r["item_id"] for r in csv.DictReader(io.StringIO(dest.read_text(encoding="utf-8")))
               if r.get("item_id")}
    acts, warnings = xer_to_activities(_read_text(xer), old)
    _backup_and_write(dest, ["activity_id", "name", "duration_days", "predecessors", "item_id"],
                      [[a.activity_id, a.name, a.duration_days, ";".join(a.predecessors), a.item_id or ""] for a in acts])
    return [f"{len(acts)} activities written to {dest.name}"] + warnings


PO_FIELDS = ["po_number", "item_id", "vendor_id", "amount_usd", "issued", "promised_date"]
DATE_FORMS = ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%b-%Y", "%d %b %Y", "%b %d, %Y")


def _date(s: str) -> date:
    for f in DATE_FORMS:
        try:
            return datetime.strptime(s.strip(), f).date()
        except ValueError:
            pass
    raise ValueError(f"unrecognised date {s!r} (use e.g. 2027-03-15)")


def import_pos(project_root: Path, src: Path, mapping: dict[str, str]) -> list[str]:
    """Write <project>/purchase_orders.csv from an ERP export. `mapping`: our field -> the export's column name.
    Note: 01/02/2027 is read day-first; prefer ISO dates in the export."""
    missing = [f for f in PO_FIELDS if f not in mapping]
    if missing:
        raise ValueError(f"map every field: missing {', '.join(missing)}")
    rows = list(csv.DictReader(io.StringIO(_read_text(src))))
    absent = [c for c in mapping.values() if rows and c not in rows[0]]
    if absent:
        raise ValueError(f"columns not in {src.name}: {', '.join(absent)}")
    out = []
    for n, r in enumerate(rows, 2):
        try:
            v = {f: r[mapping[f]].strip() for f in PO_FIELDS}
            po = PurchaseOrderRow(**{**v, "amount_usd": float(v["amount_usd"].replace(",", "").replace("$", "")),
                                     "issued": _date(v["issued"]), "promised_date": _date(v["promised_date"])})
        except (ValueError, KeyError) as e:
            raise ValueError(f"{src.name} line {n}: {e}") from None
        out.append([po.po_number, po.item_id, po.vendor_id, po.amount_usd, po.issued, po.promised_date])
    _backup_and_write(project_root / "purchase_orders.csv", PO_FIELDS, out)
    return [f"{len(out)} purchase orders written to purchase_orders.csv"]
