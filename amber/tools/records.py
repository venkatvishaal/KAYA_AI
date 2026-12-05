"""Submittal log and purchase orders (run-scoped copies of the project's CSVs)."""
from datetime import date
from typing import Literal

from psycopg.types.json import Jsonb
from pydantic import Field

from amber.core import executor
from amber.schemas import Risk
from amber.tools.base import ToolContext, ToolInput, ToolInputError, cite, register

Status = Literal["not_sent", "awaiting_vendor", "submitted", "under_review", "revise_resubmit", "approved"]


def days_late(row: dict, as_of: date) -> int:
    if row["status"] == "approved":
        return 0
    return max(0, (as_of - date.fromisoformat(row["due_date"])).days)


# ---------- submittal log ----------

class SubmittalQueryIn(ToolInput):
    submittal_id: str | None = None
    item_id: str | None = None
    vendor_id: str | None = None
    status: list[Status] | None = None
    min_days_late: int | None = Field(default=None, ge=0, description="only rows at least this many days past due")


@register("submittal_log.query", "Query the submittal log. Returns rows: submittal_id (= its email thread_id), item_id, "
          "vendor_id, vendor_name, vendor_email, description, status, due_date, last_contact, days_late (as of today).",
          Risk.read, SubmittalQueryIn)
def submittal_query(ctx: ToolContext, inp: SubmittalQueryIn) -> dict:
    as_of = ctx.sim_time.date()
    rows = [r["row"] for r in ctx.conn.execute(
        "SELECT row FROM submittal_state WHERE run_id = %s ORDER BY submittal_id", (ctx.run_id,))]
    out = []
    for r in rows:
        late = days_late(r, as_of)
        if ((inp.submittal_id and r["submittal_id"] != inp.submittal_id) or (inp.item_id and r["item_id"] != inp.item_id)
                or (inp.vendor_id and r["vendor_id"] != inp.vendor_id) or (inp.status and r["status"] not in inp.status)
                or (inp.min_days_late is not None and late < inp.min_days_late)):
            continue
        vendor = next((v for v in ctx.data.vendors if v.vendor_id == r["vendor_id"]), None)
        out.append({**r, "days_late": late, "vendor_email": vendor.contact_email if vendor else None,
                    "vendor_name": vendor.name if vendor else None})
    return {"as_of": as_of.isoformat(), "rows": out,
            "citations": [cite("row", f"submittal_log.csv#{r['submittal_id']}", f"due {r['due_date']}, status {r['status']}")
                          for r in out]}


class SubmittalUpdateIn(ToolInput):
    submittal_id: str
    status: Status | None = None
    last_contact: date | None = None
    note: str | None = Field(default=None, max_length=500)


def _submittal_fns(ctx: ToolContext):
    def fn(payload: dict) -> dict:
        row = ctx.conn.execute("SELECT row FROM submittal_state WHERE run_id = %s AND submittal_id = %s FOR UPDATE",
                               (ctx.run_id, payload["submittal_id"])).fetchone()["row"]
        after = {**row, **payload["changes"]}
        ctx.conn.execute("UPDATE submittal_state SET row = %s, updated_sim = %s WHERE run_id = %s AND submittal_id = %s",
                         (Jsonb(after), ctx.sim_time, ctx.run_id, payload["submittal_id"]))
        return {"submittal_id": payload["submittal_id"], "before": row, "after": after}
    return fn, None  # idempotent by nature: re-applying the same changes gives the same row


@register("submittal_log.update", "Update a submittal's status or last contact date (records before and after).",
          Risk.reversible, SubmittalUpdateIn)
def submittal_update(ctx: ToolContext, inp: SubmittalUpdateIn) -> dict:
    if not ctx.conn.execute("SELECT 1 FROM submittal_state WHERE run_id = %s AND submittal_id = %s",
                            (ctx.run_id, inp.submittal_id)).fetchone():
        raise ToolInputError(f"unknown submittal {inp.submittal_id}")
    changes = {k: (v.isoformat() if isinstance(v, date) else v)
               for k, v in {"status": inp.status, "last_contact": inp.last_contact}.items() if v is not None}
    if not changes:
        raise ToolInputError("nothing to update")
    payload = {"submittal_id": inp.submittal_id, "changes": changes, "note": inp.note}
    fn, _ = _submittal_fns(ctx)
    return executor.execute(ctx.conn, ctx.run_id, ctx.job_id, "submittal_log.update", inp.submittal_id, payload,
                            # sim date in the key: a status that flips back later (resubmittal) must still apply
                            {"submittal_id": inp.submittal_id, "changes": changes, "on": ctx.sim_time.date()}, fn,
                            risk=Risk.reversible, sim_time=ctx.sim_time)


# ---------- purchase orders ----------

class PoQueryIn(ToolInput):
    po_number: str | None = None
    item_id: str | None = None
    vendor_id: str | None = None


@register("purchase_orders.query", "Query purchase orders. Returns rows: po_number, item_id, vendor_id, amount_usd, issued, "
          "promised_date.", Risk.read, PoQueryIn)
def po_query(ctx: ToolContext, inp: PoQueryIn) -> dict:
    rows = [r["row"] for r in ctx.conn.execute("SELECT row FROM po_state WHERE run_id = %s ORDER BY po_number",
                                               (ctx.run_id,))]
    out = [r for r in rows if not ((inp.po_number and r["po_number"] != inp.po_number)
                                   or (inp.item_id and r["item_id"] != inp.item_id)
                                   or (inp.vendor_id and r["vendor_id"] != inp.vendor_id))]
    return {"rows": out, "citations": [cite("po", f"purchase_orders.csv#{r['po_number']}",
                                            f"promised {r['promised_date']}") for r in out]}


class PoIssueIn(ToolInput):
    package_id: str
    item_id: str
    vendor_id: str
    amount_usd: float = Field(gt=0)
    promised_date: date
    basis: str = Field(max_length=500, description="why this vendor and amount, with source references")


def _po_fns(ctx: ToolContext):
    def fn(payload: dict) -> dict:
        po_number = f"PO-{payload['idem_key'][:6].upper()}"
        row = {"po_number": po_number, "item_id": payload["item_id"], "vendor_id": payload["vendor_id"],
               "amount_usd": payload["amount_usd"], "issued": ctx.sim_time.date().isoformat(),
               "promised_date": payload["promised_date"]}
        ctx.conn.execute("INSERT INTO po_state (run_id, po_number, row, idem_key) VALUES (%s,%s,%s,%s)"
                         " ON CONFLICT DO NOTHING", (ctx.run_id, po_number, Jsonb(row), payload["idem_key"]))
        return verify(payload)

    def verify(payload: dict) -> dict | None:
        r = ctx.conn.execute("SELECT row FROM po_state WHERE run_id = %s AND idem_key = %s",
                             (ctx.run_id, payload["idem_key"])).fetchone()
        return r["row"] if r else None

    return fn, verify


def po_key_fields(package_id: str, item_id: str, vendor_id: str) -> dict:
    # Amount isn't in the key: a changed amount must not create a second PO for the same package and vendor.
    return {"package_id": package_id, "item_id": item_id, "vendor_id": vendor_id}


def po_key(ctx: ToolContext, inp: "PoIssueIn") -> str:
    return executor.idem_key(ctx.job_id, "purchase_orders.issue", inp.vendor_id,
                             po_key_fields(inp.package_id, inp.item_id, inp.vendor_id))


@register("purchase_orders.issue", "Issue a purchase order. Irreversible: always needs an approval for this exact PO.",
          Risk.irreversible, PoIssueIn, key_for=lambda ctx, inp: po_key(ctx, inp), amount_field="amount_usd")
def po_issue(ctx: ToolContext, inp: PoIssueIn) -> dict:
    if inp.vendor_id not in {v.vendor_id for v in ctx.data.vendors}:
        raise ToolInputError(f"unknown vendor {inp.vendor_id}")
    if inp.item_id not in {i.item_id for i in ctx.data.items}:
        raise ToolInputError(f"unknown item {inp.item_id}")
    if inp.package_id not in {p.package_id for p in ctx.data.project.packages}:
        raise ToolInputError(f"unknown package {inp.package_id}")
    kf = po_key_fields(inp.package_id, inp.item_id, inp.vendor_id)
    idem = executor.idem_key(ctx.job_id, "purchase_orders.issue", inp.vendor_id, kf)
    payload = {**inp.model_dump(mode="json"), "idem_key": idem}
    fn, verify = _po_fns(ctx)
    result = executor.execute(ctx.conn, ctx.run_id, ctx.job_id, "purchase_orders.issue", inp.vendor_id, payload, kf, fn,
                              risk=Risk.irreversible, sim_time=ctx.sim_time, approval_id=ctx.approval_id, verify=verify)
    return {**result, "idem_key": idem}


class PoUpdatePromisedIn(ToolInput):
    po_number: str
    promised_date: date
    source: str = Field(max_length=200, description="where the new date came from, e.g. an email id")


def _po_update_fns(ctx: ToolContext):
    def fn(payload: dict) -> dict:
        row = ctx.conn.execute("SELECT row FROM po_state WHERE run_id = %s AND po_number = %s",
                               (ctx.run_id, payload["po_number"])).fetchone()["row"]
        after = {**row, "promised_date": payload["promised_date"]}
        ctx.conn.execute("UPDATE po_state SET row = %s WHERE run_id = %s AND po_number = %s",
                         (Jsonb(after), ctx.run_id, payload["po_number"]))
        return {"po_number": payload["po_number"], "before": row, "after": after, "source": payload["source"]}
    return fn, None


@register("purchase_orders.update_promised", "Record a new promised delivery date on a PO (records before and after).",
          Risk.reversible, PoUpdatePromisedIn)
def po_update_promised(ctx: ToolContext, inp: PoUpdatePromisedIn) -> dict:
    if not ctx.conn.execute("SELECT 1 FROM po_state WHERE run_id = %s AND po_number = %s",
                            (ctx.run_id, inp.po_number)).fetchone():
        raise ToolInputError(f"unknown PO {inp.po_number}")
    payload = inp.model_dump(mode="json")
    fn, _ = _po_update_fns(ctx)
    return executor.execute(ctx.conn, ctx.run_id, ctx.job_id, "purchase_orders.update_promised", inp.po_number,
                            payload, {"po_number": inp.po_number, "promised_date": payload["promised_date"],
                                      "on": ctx.sim_time.date()}, fn, risk=Risk.reversible, sim_time=ctx.sim_time)


def recovery_handlers(ctx: ToolContext) -> dict:
    return {"submittal_log.update": _submittal_fns(ctx), "purchase_orders.issue": _po_fns(ctx),
            "purchase_orders.update_promised": _po_update_fns(ctx)}
