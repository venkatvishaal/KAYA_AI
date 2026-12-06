"""Check a project's data folder: schemas load, references resolve, PDFs exist.

Usage: python scripts/validate_data.py alpha
Exit code 0 = valid. Does not read ground_truth/.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from amber import project_data  # noqa: E402


def check(project: str) -> list[str]:
    pd = project_data.load(project)
    errors: list[str] = []
    item_ids = {i.item_id for i in pd.items}
    vendor_ids = {v.vendor_id for v in pd.vendors}
    person_ids = {p.person_id for p in pd.people}
    activity_ids = {a.activity_id for a in pd.activities}
    po_numbers = {p.po_number for p in pd.purchase_orders}

    def need(cond: bool, msg: str):
        if not cond:
            errors.append(msg)

    for pkg in pd.project.packages:
        for i in pkg.item_ids:
            need(i in item_ids, f"package {pkg.package_id}: unknown item {i}")
    for p in pd.people:
        need(p.delegate is None or p.delegate in person_ids, f"person {p.person_id}: unknown delegate {p.delegate}")
        need(p.role in pd.project.approval_limits_usd, f"person {p.person_id}: role {p.role} has no approval limit")
    for it in pd.items:
        for a in [*it.schedule_activity_ids, it.delivery_activity, it.award_activity]:
            need(a is None or a in activity_ids, f"item {it.item_id}: unknown activity {a}")
        need(it.po_number is None or it.po_number in po_numbers, f"item {it.item_id}: unknown PO {it.po_number}")
    for s in pd.submittals:
        need(s.item_id in item_ids, f"{s.submittal_id}: unknown item {s.item_id}")
        need(s.vendor_id in vendor_ids, f"{s.submittal_id}: unknown vendor {s.vendor_id}")
    for po in pd.purchase_orders:
        need(po.item_id in item_ids, f"{po.po_number}: unknown item {po.item_id}")
        need(po.vendor_id in vendor_ids, f"{po.po_number}: unknown vendor {po.vendor_id}")

    seen: set[str] = set()
    for a in pd.activities:  # schedule must be listed in dependency order with known predecessors
        for p in a.predecessors:
            need(p.split("+")[0] in seen, f"activity {a.activity_id}: predecessor {p} unknown or listed later")
        need(a.item_id is None or a.item_id in item_ids, f"activity {a.activity_id}: unknown item {a.item_id}")
        seen.add(a.activity_id)

    ids = [e.email_id for e in pd.mailbox]
    need(len(ids) == len(set(ids)), "mailbox: duplicate email_id")

    src = pd.root / "src"
    for md in src.rglob("*.md"):
        pdf = pd.root / md.relative_to(src).with_suffix(".pdf")
        need(pdf.exists(), f"missing PDF for {md.relative_to(pd.root)}; run scripts/make_pdfs.py {project}")

    for stream in sorted((pd.root / "events").glob("*.yaml")):
        try:
            for e in project_data.load_events(project, stream.name):
                need(e.item_id is None or e.item_id in item_ids, f"{stream.name}: unknown item {e.item_id}")
                need(e.vendor_id is None or e.vendor_id in vendor_ids, f"{stream.name}: unknown vendor {e.vendor_id}")
        except Exception as ex:  # report every broken stream, not just the first
            errors.append(f"{stream.name}: {ex}")
    return errors


def main(project: str) -> int:
    errors = check(project)
    for e in errors:
        print("ERROR", e)
    print(f"{project}: {'OK' if not errors else f'{len(errors)} error(s)'}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "alpha"))
