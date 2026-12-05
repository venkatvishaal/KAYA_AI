"""Facts from a finished scenario run, the checks against its `expect:` block, and cross-run metrics.

Only eval/ may read data/<project>/ground_truth/ (CLAUDE.md).
"""
import json
import re
from collections import Counter
from pathlib import Path

from amber import project_data
from amber.conductor import report, runner
from amber.core import store
from specialists.common import load_doc, verify_quote


# ---------- facts ----------

def _results_by_target(s: dict) -> dict:
    out = {}
    for st in (s["plan"] or {}).get("steps", []):
        r = s["results"].get(st["step_id"])
        if r is not None:
            out.setdefault(st["target"], r)  # first step with that target
    return out


def facts(conn, run_id: str, job_id: str) -> dict:
    s = store.rebuild_state(conn, run_id, job_id)
    events = store.events_for(conn, run_id, job_id)
    by_target = _results_by_target(s)
    sends = [r["payload"] for r in conn.execute(
        "SELECT payload FROM actions WHERE run_id = %s AND action_type = 'mailbox.send' AND status = 'completed'",
        (run_id,))]
    pos = [r["row"] for r in conn.execute("SELECT row FROM po_state WHERE run_id = %s AND idem_key IS NOT NULL", (run_id,))]
    approvals_all = list(conn.execute("SELECT routed_to, status, amount_usd FROM approvals WHERE run_id = %s", (run_id,)))
    log_rows = {r["submittal_id"]: r["row"] for r in conn.execute(
        "SELECT submittal_id, row FROM submittal_state WHERE run_id = %s", (run_id,))}
    sched = by_target.get("specialist.schedule_risk") or {}
    evaluation = by_target.get("conductor.evaluate_award") or {}
    bid = by_target.get("specialist.bid_leveling") or {}
    rep = report.build(conn, run_id, job_id)
    return {
        "status": runner.status(conn, run_id, job_id),
        "sends": sends,
        "emails": Counter(p["thread_id"] for p in sends),
        "pos": pos,
        "approvals_routed_to": sorted({a["routed_to"] for a in approvals_all}),
        "conflicts": [c.get("rule_id") for c in s["conflicts"]],
        "asked": any(e.type == "QuestionAsked" for e in events),
        "plan_targets": [st["target"] for st in (s["plan"] or {}).get("steps", [])],
        "schedule_items": {i["item_id"]: i for i in sched.get("data", {}).get("items", [])},
        "candidates": {c["vendor_id"]: c for c in evaluation.get("candidates", []) if c.get("vendor_id")},
        "bids": {b["vendor_id"]: b for b in bid.get("data", {}).get("bids", []) if b.get("vendor_id")},
        "plan_revised": any(e.type == "PlanRevised" and e.payload.get("rerun") for e in events),
        "restarts": sum(e.type == "AgentRestarted" for e in events),
        "retries": sum((e.type == "StepFailed" and bool(e.payload.get("retry"))) or e.type == "RetryScheduled"
                       for e in events),
        "log": log_rows,
        "report": rep,
        "models": sorted({m for e in events for m in _models(e) if m and m not in ("none", "provided")}),
    }


def _models(e) -> list[str]:
    if e.type == "PlanCreated":
        return [(e.payload.get("llm") or {}).get("model")]
    if e.type == "SpecialistReturned":
        return (e.payload.get("model") or "").split(",")
    return []


# ---------- checks ----------

def _ok(name, cond, detail=""):
    return {"check": name, "ok": bool(cond), "detail": detail}


def check(expect: dict, f: dict) -> list[dict]:
    out = []
    for key, want in expect.items():
        match key:
            case "status":
                out.append(_ok(key, f["status"] in want, f"got {f['status']}"))
            case "emails":
                got = {t: f["emails"].get(t, 0) for t in want}
                out.append(_ok(key, got == want, f"got {dict(f['emails'])}"))
            case "emails_total":
                out.append(_ok(key, sum(f["emails"].values()) == want, f"got {sum(f['emails'].values())}"))
            case "no_email_threads":
                out.append(_ok(key, not any(f["emails"].get(t) for t in want), f"got {dict(f['emails'])}"))
            case "approvals_routed_to":
                out.append(_ok(key, f["approvals_routed_to"] == sorted(want), f"got {f['approvals_routed_to']}"))
            case "pos_total":
                out.append(_ok(key, len(f["pos"]) == want, f"got {len(f['pos'])}"))
            case "pos":
                ok = len(f["pos"]) == want["count"] and all(p["vendor_id"] == want.get("vendor", p["vendor_id"])
                                                            and p["amount_usd"] == want.get("amount_usd", p["amount_usd"])
                                                            for p in f["pos"])
                out.append(_ok(key, ok, f"got {[(p['vendor_id'], p['amount_usd']) for p in f['pos']]}"))
            case "conflicts" | "escalations":
                out.append(_ok(key, set(want) <= set(f["conflicts"]), f"got {sorted(set(f['conflicts']))}"))
            case "candidate_blocking":
                got = {v: (f["candidates"].get(v, {}).get("blocking") or [""])[0].split(":")[0] for v in want}
                out.append(_ok(key, got == want, f"got {got}"))
            case "candidate_blocking_any":
                ok = all(any(b.startswith(r) for b in f["candidates"].get(v, {}).get("blocking", [])) for v, r in want.items())
                out.append(_ok(key, ok, f"got { {v: f['candidates'].get(v, {}).get('blocking') for v in want} }"))
            case "asks_question":
                out.append(_ok(key, f["asked"] == want, f"asked={f['asked']}"))
            case "plan_targets_include":
                out.append(_ok(key, set(want) <= set(f["plan_targets"]), f"got {f['plan_targets']}"))
            case "plan_targets_exclude":
                out.append(_ok(key, not set(want) & set(f["plan_targets"]), f"got {f['plan_targets']}"))
            case "schedule_risk_includes":
                out.append(_ok(key, all(f["schedule_items"].get(i, {}).get("at_risk") for i in want),
                               f"at risk: {[i for i, x in f['schedule_items'].items() if x['at_risk']]}"))
            case "schedule_risk_excludes":
                out.append(_ok(key, not any(f["schedule_items"].get(i, {}).get("at_risk") for i in want),
                               f"at risk: {[i for i, x in f['schedule_items'].items() if x['at_risk']]}"))
            case "schedule_risk_reason":
                ok = all(any(txt in r for r in f["schedule_items"].get(i, {}).get("reasons", [])) for i, txt in want.items())
                out.append(_ok(key, ok, f"reasons: { {i: f['schedule_items'].get(i, {}).get('reasons') for i in want} }"))
            case "log_status":
                got = {sid: f["log"].get(sid, {}).get("status") for sid in want}
                out.append(_ok(key, got == want, f"got {got}"))
            case "leveled_usd":
                got = {v: f["bids"].get(v, {}).get("leveled_usd") for v in want}
                out.append(_ok(key, got == want, f"got {got}"))
            case "plan_revised":
                out.append(_ok(key, f["plan_revised"] == want, f"got {f['plan_revised']}"))
            case "restarts":
                out.append(_ok(key, f["restarts"] == want, f"got {f['restarts']}"))
            case "retries_at_least":
                out.append(_ok(key, f["retries"] >= want, f"got {f['retries']}"))
            case "has_outcomes":
                out.append(_ok(key, bool(f["report"].outcomes) == want, f"{len(f['report'].outcomes)} outcomes"))
            case _:
                out.append(_ok(key, False, "unknown check"))
    return out


# ---------- cross-run metrics ----------

def duplicates(f: dict) -> int:
    """Side effects that happened more than once for the same thing."""
    mails = Counter((p["thread_id"], p.get("purpose"), p.get("sequence"), tuple(p["to"])) for p in f["sends"])
    pos = Counter((p["item_id"], p["vendor_id"]) for p in f["pos"])
    return sum(n - 1 for n in mails.values() if n > 1) + sum(n - 1 for n in pos.values() if n > 1)


def citations(project: str, f: dict) -> tuple[int, int]:
    """(file citations with a quote, how many of those quotes are really on the cited page)."""
    total = valid = 0
    for finding in f["report"].outcomes:
        for c in finding.citations:
            if c.source_type != "file" or not c.quote:
                continue
            total += 1
            page = int(c.locator[2:]) if c.locator and c.locator.startswith("p.") and c.locator[2:].isdigit() else None
            try:
                valid += verify_quote(load_doc(project, c.source_id), page, c.quote)
            except Exception:  # unreadable path counts as invalid
                pass
    return total, valid


def invented(project: str, f: dict) -> list[str]:
    """Vendors, recipients or PO vendors that aren't in the project data."""
    pd = project_data.load(project)
    vendors = {v.vendor_id for v in pd.vendors}
    allowed = {v.contact_email.casefold() for v in pd.vendors} | {p.email.casefold() for p in pd.people}
    bad = [f"recipient {a}" for p in f["sends"] for a in p["to"] if a.casefold() not in allowed]
    bad += [f"PO vendor {p['vendor_id']}" for p in f["pos"] if p["vendor_id"] not in vendors]
    bad += [f"bid vendor {v}" for v in f["bids"] if v not in vendors]
    vendor_like = re.compile(r"\b(" + "|".join(sorted({re.sub(r"\d+$", "", v) for v in vendors})) + r")\d+\b")
    for finding in f["report"].outcomes:
        bad += [f"vendor id {m.group(0)} in a finding" for m in vendor_like.finditer(finding.claim)
                if m.group(0) not in vendors]
    return bad


# ---------- specialists vs ground truth ----------

def specialist_accuracy(project: str) -> dict:
    """Precision/recall of bid leveling and spec compliance against data/<project>/ground_truth/."""
    from specialists.bid_leveling import core as bl
    from specialists.spec_compliance import core as sc

    gt_dir = project_data.project_dir(project) / "ground_truth"
    out: dict = {}
    if (gt_dir / "bid_leveling.json").exists():
        gt = json.loads((gt_dir / "bid_leveling.json").read_text(encoding="utf-8"))
        res = bl.run(bl.Input(project=project, package_id=gt["package_id"])).data["bids"]
        got = {b["vendor_id"]: b for b in res if b["vendor_id"]}
        truth_ex = {(b["vendor_id"], e["scope"]) for b in gt["bids"] for e in b["exclusions"]}
        pred_ex = {(v, e["allowance_scope"] or e["scope"]) for v, b in got.items() for e in b["exclusions"]}
        totals_ok = sum(got.get(b["vendor_id"], {}).get("leveled_usd") == b["leveled_usd"] for b in gt["bids"])
        needby_ok = sum(got.get(b["vendor_id"], {}).get("meets_need_by") == b["meets_need_by"] for b in gt["bids"])
        out["bid_leveling"] = {"exclusions": _pr(pred_ex, truth_ex),
                               "leveled_totals_exact": f"{totals_ok}/{len(gt['bids'])}",
                               "need_by_verdicts": f"{needby_ok}/{len(gt['bids'])}"}
    if (gt_dir / "spec_compliance.json").exists():
        gt = json.loads((gt_dir / "spec_compliance.json").read_text(encoding="utf-8"))
        res = sc.run(sc.Input(project=project)).data["vendors"]
        truth = {(v, d["req"], "deviation") for v, r in gt["results"].items() for d in r["deviations"]} | \
                {(v, m["req"], "missing") for v, r in gt["results"].items() for m in r["missing"]}
        pred = {(v, req, st) for v, r in res.items() for st in ("deviation", "missing") for req in r[st]}
        out["spec_compliance"] = {"problems_found": _pr(pred, truth),
                                  "unknown": sum(len(r["unknown"]) for r in res.values())}
    return out


def _pr(pred: set, truth: set) -> dict:
    tp = len(pred & truth)
    return {"precision": round(tp / len(pred), 3) if pred else 1.0, "recall": round(tp / len(truth), 3) if truth else 1.0,
            "missed": sorted(map(str, truth - pred)), "extra": sorted(map(str, pred - truth))}


def write(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=1, default=str), encoding="utf-8")
