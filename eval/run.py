"""Evaluation harness: python -m eval.run --project alpha [--only g01_chase_planner] [--fresh]

Runs every scenario in eval/scenarios/<project>/*.yaml in its own simulated run (specialists called directly),
applies the approval policy each simulated morning, scores the expectations, and writes
eval/results/<date>-<project>.md and .json.
"""
import argparse
import os
import subprocess
import sys
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from amber import config
from amber.conductor.planner import PlanDraft
from amber.core import approvals, db
from amber.sim.clock import from_label
from amber.sim.replayer import Simulator
from eval import score
from eval.plans import PLANS

ROOT = config.ROOT
POLICIES = {"approve_all", "approve_none", "reject_first"}


def load_scenarios(project: str, only: str | None = None) -> list[dict]:
    out = []
    for f in sorted((ROOT / "eval" / "scenarios" / project).glob("*.yaml")):
        out += yaml.safe_load(f.read_text(encoding="utf-8")) or []
    ids = [s["id"] for s in out]
    assert len(ids) == len(set(ids)), "duplicate scenario ids"
    return [s for s in out if not only or s["id"] == only]


def _apply_policy(sim: Simulator, job_id: str, policy: str, state: dict) -> None:
    if policy not in POLICIES:
        raise ValueError(f"unknown approve_policy {policy}")
    if policy == "approve_none":
        return
    for _ in range(10):
        pending = approvals.list_pending(sim.conn, sim.run_id, job_id)
        if not pending:
            return
        for a in pending:
            if policy == "reject_first" and not state.get("rejected"):
                approvals.reject(sim.conn, a["approval_id"], a["routed_to"], sim.now, reason="eval: reject first")
                state["rejected"] = True
            else:
                approvals.approve(sim.conn, a["approval_id"], a["routed_to"], sim.now, reason="eval: approve")
        sim.tick()


def run_scenario(conn, project: str, sc: dict) -> dict:
    started = time.monotonic()
    plan = sc.get("plan")  # a name from eval/plans.py, or an inline PlanDraft (other projects use their own ids)
    draft = PlanDraft.model_validate(PLANS[plan] if isinstance(plan, str) else plan) if plan else None
    policy, state = sc.get("approve_policy", "approve_all"), {}
    sim = Simulator.new(conn, project, sc.get("events", []), via="direct")
    job_id = sim.start_job(sc["job"], at=sc.get("start", "day 1 09:00"), draft=draft)
    _apply_policy(sim, job_id, policy, state)
    if sc.get("until"):
        until = from_label(sc["until"], sim.start)
        resume_at = from_label(sc["resume_at"], sim.start) if sc.get("resume_at") else None
        t = sim.now
        while t < until:
            t = min(until, datetime.combine((t + timedelta(days=1)).date(), datetime.min.time()).replace(hour=9))
            if resume_at and resume_at <= t:
                sim.advance_to(resume_at)
                sim = Simulator.resume(db.connect(), sim.run_id)  # new process: nothing carried in memory
                resume_at = None
            sim.advance_to(t)
            _apply_policy(sim, job_id, policy, state)
    f = score.facts(sim.conn, sim.run_id, job_id)
    checks = score.check(sc.get("expect", {}), f)
    cites_total, cites_valid = score.citations(project, f)
    return {"id": sc["id"], "group": sc.get("group", ""), "run_id": sim.run_id, "job_id": job_id,
            "status": f["status"], "passed": all(c["ok"] for c in checks), "checks": checks,
            "duplicates": score.duplicates(f), "invented": score.invented(project, f),
            "citations": [cites_total, cites_valid], "conflicts": sorted(set(f["conflicts"])),
            "restart_scenario": bool(f["restarts"]), "models": f["models"],
            "seconds": round(time.monotonic() - started, 1), "uses_planner": not sc.get("plan")}


def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=ROOT, check=True).stdout.strip()
    except Exception:  # not a git checkout
        return "unknown"


def summarize(results: list[dict], spec_acc: dict) -> dict:
    ran = [r for r in results if "error" not in r]
    by_group = {}
    for g in sorted({r["group"] for r in results}):
        rs = [r for r in results if r["group"] == g]
        by_group[g] = f"{sum(r.get('passed', False) for r in rs)}/{len(rs)}"
    cites = [sum(r["citations"][0] for r in ran), sum(r["citations"][1] for r in ran)]
    restarts = [r for r in ran if r["restart_scenario"]]
    return {
        "task_success": f"{sum(r['passed'] for r in ran)}/{len(results)}",
        "by_group": by_group,
        "duplicate_actions": sum(r["duplicates"] for r in ran),
        "invented_entities": sum(len(r["invented"]) for r in ran),
        "citation_validity": f"{cites[1]}/{cites[0]}",
        "restart_recovery": f"{sum(r['passed'] for r in restarts)}/{len(restarts)}",
        "errors": sum("error" in r for r in results),
        "avg_seconds_per_scenario": round(sum(r["seconds"] for r in ran) / max(len(ran), 1), 1),
        "models": sorted({m for r in ran for m in r["models"]}),
        "cost_usd": 0.0,
        "specialists": spec_acc,
    }


def to_markdown(project: str, meta: dict, summary: dict, results: list[dict]) -> str:
    lines = [f"# Evaluation: {project} ({meta['date']}, commit {meta['commit']})", "",
             "| Metric | Result |", "|---|---|"]
    for k in ("task_success", "duplicate_actions", "invented_entities", "citation_validity", "restart_recovery",
              "errors", "avg_seconds_per_scenario", "cost_usd"):
        lines.append(f"| {k.replace('_', ' ')} | {summary[k]} |")
    lines.append(f"| by group | {', '.join(f'{g}: {v}' for g, v in summary['by_group'].items())} |")
    lines.append(f"| models | {', '.join(summary['models']) or '-'} |")
    for name, acc in summary["specialists"].items():
        for metric, v in acc.items():
            shown = (f"precision {v['precision']}, recall {v['recall']}" if isinstance(v, dict) else v)
            lines.append(f"| {name}: {metric.replace('_', ' ')} | {shown} |")
    lines += ["", "| Scenario | Group | Planner | Pass | Status | Failed checks | Escalations | Seconds |",
              "|---|---|---|---|---|---|---|---|"]
    for r in results:
        if "error" in r:
            lines.append(f"| {r['id']} | {r['group']} | | ERROR | | {r['error'][:120]} | | |")
            continue
        failed = "; ".join(f"{c['check']} ({c['detail'][:80]})" for c in r["checks"] if not c["ok"]) or "-"
        lines.append(f"| {r['id']} | {r['group']} | {'yes' if r['uses_planner'] else 'no'} | "
                     f"{'yes' if r['passed'] else 'NO'} | {r['status']} | {failed} | {', '.join(r['conflicts']) or '-'} | "
                     f"{r['seconds']} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(prog="eval.run")
    ap.add_argument("--project", default="alpha")
    ap.add_argument("--only")
    ap.add_argument("--fresh", action="store_true", help="bypass the LLM cache (uses free-tier quota)")
    ap.add_argument("--no-planner", action="store_true", help="skip scenarios that call the planner LLM")
    ap.add_argument("--cache-only", action="store_true",
                    help="never call a model: answers must come from the LLM cache (no quota, repeatable)")
    args = ap.parse_args()
    if args.fresh and args.cache_only:
        ap.error("--fresh and --cache-only contradict each other")
    if args.fresh:
        os.environ["AMBER_NO_CACHE"] = "1"
    if args.cache_only:
        os.environ["AMBER_CACHE_ONLY"] = "1"
    scenarios = [s for s in load_scenarios(args.project, args.only) if not (args.no_planner and not s.get("plan"))]
    if not scenarios:
        print(f"no scenarios in eval/scenarios/{args.project}/")
        return 1
    conn = db.connect()
    db.migrate(conn)
    results = []
    for sc in scenarios:
        try:
            r = run_scenario(conn, args.project, sc)
        except Exception as e:  # one broken scenario must not hide the others
            r = {"id": sc["id"], "group": sc.get("group", ""), "error": f"{type(e).__name__}: {e}",
                 "trace": traceback.format_exc(limit=3)}
        results.append(r)
        print(f"{r['id']:40s} {'ERROR ' + r['error'][:80] if 'error' in r else ('pass' if r['passed'] else 'FAIL')}")
    spec_acc = {} if args.only else score.specialist_accuracy(args.project)
    meta = {"date": datetime.now().strftime("%Y-%m-%d %H:%M"), "commit": _commit(), "project": args.project,
            "fresh": args.fresh}
    summary = summarize(results, spec_acc)
    out_dir = ROOT / "eval" / "results"
    stem = f"{datetime.now():%Y%m%d-%H%M}-{args.project}" + (f"-{args.only}" if args.only else "")
    score.write(out_dir / f"{stem}.json", {"meta": meta, "summary": summary, "results": results})
    (out_dir / f"{stem}.md").write_text(to_markdown(args.project, meta, summary, results), encoding="utf-8")
    print("\n" + to_markdown(args.project, meta, summary, results).split("\n| Scenario")[0])
    print(f"written: eval/results/{stem}.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
