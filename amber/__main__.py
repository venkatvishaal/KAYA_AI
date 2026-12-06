"""CLI: python -m amber <command>"""
import argparse
import sys

from pydantic import BaseModel

from amber import config, llm


class _Ping(BaseModel):
    ok: bool


def doctor() -> int:
    rows: list[tuple[str, str]] = []
    rows.append(("python", "OK " + sys.version.split()[0] if sys.version_info >= (3, 12) else "FAIL need 3.12+"))
    rows.append(("gemini keys", f"{len(config.GEMINI_API_KEYS)} configured"))

    any_ok = False
    for ep in llm.endpoints_from_config():
        try:
            _, meta = llm.complete([{"role": "user", "content": "Reply with the word ok"}],
                                   endpoints=[ep], sleep=lambda s: None)
            rows.append((ep.id, f"OK {meta['latency_ms']} ms"))
            any_ok = True
        except llm.LLMError as e:
            rows.append((ep.id, "FAIL " + str(e)[:100]))

    if any_ok:
        try:
            out, meta = llm.complete([{"role": "user", "content": 'Return {"ok": true}'}], _Ping)
            rows.append(("json schema mode", f"OK via {meta['model']} key{meta['key_index']}" if out.ok else "FAIL"))
        except llm.LLMError as e:
            rows.append(("json schema mode", "FAIL " + str(e)[:100]))

    rows.append(("database", _check_db()))

    width = max(len(r[0]) for r in rows)
    for name, status in rows:
        print(f"{name.ljust(width)}  {status}")
    return 0 if any_ok else 1


def _check_db() -> str:
    if not config.DATABASE_URL:
        return "not configured (DATABASE_URL empty; needed from phase 2)"
    try:
        import psycopg
        with psycopg.connect(config.DATABASE_URL, connect_timeout=5) as conn:
            return "OK " + conn.execute("select version()").fetchone()[0].split(",")[0]
    except Exception as e:  # report any connection problem, never the URL (it holds a password)
        return f"FAIL {type(e).__name__}: {str(e).splitlines()[0][:100]}"


def _sim_cli(args) -> int:
    from amber.conductor import report, runner
    from amber.core import approvals, db, log
    from amber.sim.replayer import SIM_JOB, Simulator

    with db.connect() as conn:
        db.migrate(conn)
        if args.cmd == "sim":
            sim = Simulator.new(conn, args.project, [s.strip() for s in args.events.split(",") if s.strip()],
                                via=args.via, auto_approve=args.auto_approve)
            sim.start_job(args.job, at="day 1 09:00")
        else:
            sim = Simulator.resume(conn, args.run)
        sim.advance_to(args.until)
        _print_sim(sim)
    return 0


def _print_sim(sim) -> None:
    """Day-by-day timeline, then each job's report."""
    from amber.conductor import report, runner
    from amber.core import approvals, log
    from amber.sim.replayer import SIM_JOB

    day = None
    for line in log.render(sim.conn, sim.run_id):
        if "about to " in line or " started (" in line:
            continue  # keep the timeline readable; full detail: python -m amber log <run>
        d = line.split("  ")[0].rsplit(" ", 1)[0]
        if d != day:
            print(f"\n=== {d} ===")
            day = d
        print("  " + line.split("  ", 1)[1])
    for job in sim.jobs():
        if job == SIM_JOB:
            continue
        print("\n" + report.markdown(sim.conn, sim.run_id, job))
        print(f"\nstatus: {runner.status(sim.conn, sim.run_id, job)}   run: {sim.run_id}   job: {job}"
              f"   restarts: {sim.restarts}")
        for a in approvals.list_pending(sim.conn, sim.run_id, job):
            print(f"pending approval {a['approval_id']} for {a['routed_to']}: python -m amber approve "
                  f"{a['approval_id']} --as {a['routed_to']}")


PROCURE_JOB = "Get the 480 V switchgear package for Project Alpha ordered by 2027-03-15 within budget"
CHASE_JOB = ("Chase every submittal more than a week late, update the log as vendors reply, and tell me which ones "
             "put the schedule at risk, you may send reminders")


def _new_project(name: str) -> int:
    import json
    import re
    import shutil

    if not re.fullmatch(r"[a-z0-9_]+", name) or name.startswith("_"):
        print("name must be lowercase letters, digits and _ (not starting with _)")
        return 1
    dest = config.ROOT / "data" / name
    if dest.exists():
        print(f"data/{name} already exists")
        return 1
    shutil.copytree(config.ROOT / "data" / "_template", dest)
    pj = dest / "project.json"
    proj = json.loads(pj.read_text(encoding="utf-8"))
    proj["project_id"] = name
    pj.write_text(json.dumps(proj, indent=2) + "\n", encoding="utf-8")
    print(f"created data/{name}/ - fill it in (docs/USE_YOUR_OWN_DATA.md), then: python scripts/validate_data.py {name}")
    return 0


def _demo_cli(args) -> int:
    """The two showcase jobs on Project Alpha, approvals given by the routed person (demo only)."""
    from amber.conductor.planner import PlanDraft
    from amber.core import db, store
    from amber.sim.replayer import Simulator
    from eval.plans import PLANS

    def plan(name):
        return PlanDraft.model_validate(PLANS[name]) if args.offline else None

    with db.connect() as conn:
        db.migrate(conn)
        sims = []
        for title, job, name, streams, until in [
            ("1/2  Order the 480 V switchgear (specialists, conflicts, approval)", PROCURE_JOB, "procure", [], None),
            ("2/2  Chase late submittals through a simulated week (replies, outage, restart, injection email, "
             "date slip)", CHASE_JOB, "chase", ["standard_week", "injection"], "day 10 17:00")]:
            print("\n" + "#" * 100 + f"\n# DEMO {title}\n" + "#" * 100)
            sim = Simulator.new(conn, "alpha", streams, via=args.via, auto_approve=True)
            sim.start_job(job, at="day 1 09:00", draft=plan(name))
            if until:
                sim.advance_to(until)
            _print_sim(sim)
            sims.append(sim)
        failed = [e for s in sims for e in store.events_for(s.conn, s.run_id)
                  if e.type in ("StepFailed", "QuestionAsked") and "LLM" in str(e.payload)]
        if failed:
            print("\nSome model calls failed. Add a free Gemini key to .env (python -m amber doctor checks it), "
                  "or run with --offline on a machine whose LLM cache is warm.")
        print("\nNext: see it in the dashboard:  .venv\\Scripts\\streamlit run dashboard/app.py"
              "\n      measure it:              .venv\\Scripts\\python -m eval.run --project alpha --no-planner")
    return 1 if failed else 0


def _job_cli(args) -> int:
    from datetime import datetime, time

    from amber import project_data
    from amber.conductor import report, runner
    from amber.core import approvals, db, log, store

    with db.connect() as conn:
        db.migrate(conn)
        if args.cmd == "run":
            pd = project_data.load(args.project)
            now = datetime.combine(pd.project.sim_start, time(9, 0))
            run_id = store.new_run(conn, args.project, pd.project.sim_start, note="cli")
            job_id = runner.submit_job(conn, run_id, args.project, args.job, now, via=args.via)
            for _ in range(5 if args.auto_approve else 0):
                pending = approvals.list_pending(conn, run_id, job_id)
                if not pending:
                    break
                for a in pending:
                    approvals.approve(conn, a["approval_id"], a["routed_to"], now, reason="--auto-approve (demo)")
                runner.advance(conn, run_id, job_id, now)
        elif args.cmd == "approve":
            row = conn.execute("SELECT run_id, job_id FROM approvals WHERE approval_id = %s", (args.approval_id,)).fetchone()
            if row is None:
                print(f"unknown approval {args.approval_id}")
                return 1
            run_id, job_id = row["run_id"], row["job_id"]
            now = store.rebuild_state(conn, run_id, job_id)["last_sim_time"]
            (approvals.reject if args.reject else approvals.approve)(conn, args.approval_id, args.person, now, args.reason)
            runner.advance(conn, run_id, job_id, now)
        else:
            run_id, job_id = args.run_id, args.job_id
        print("\n".join(log.render(conn, run_id, job_id)))
        print("\n" + report.markdown(conn, run_id, job_id))
        print(f"\nstatus: {runner.status(conn, run_id, job_id)}   run: {run_id}   job: {job_id}")
        for a in approvals.list_pending(conn, run_id, job_id):
            print(f"pending approval {a['approval_id']} for {a['routed_to']}: python -m amber approve "
                  f"{a['approval_id']} --as {a['routed_to']}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(prog="amber")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", help="check Python, LLM keys and database")
    sub.add_parser("migrate", help="create or update database tables")
    lg = sub.add_parser("log", help="print the action log of a run")
    lg.add_argument("run_id")
    lg.add_argument("--job")
    sp = sub.add_parser("specialist", help="run one specialist and print its JSON result")
    sp.add_argument("name", choices=["bid_leveling", "spec_compliance", "lead_time", "schedule_risk"])
    sp.add_argument("--project", default="alpha")
    sp.add_argument("--input-file", help="JSON file with the specialist's input (default: demo input)")
    rn = sub.add_parser("run", help="give the agent a job in plain English")
    rn.add_argument("--project", default="alpha")
    rn.add_argument("--job", required=True)
    rn.add_argument("--via", choices=["mcp", "direct"], default="mcp", help="how specialists are called")
    rn.add_argument("--auto-approve", action="store_true", help="approve every request as the routed person (demo only)")
    ap = sub.add_parser("approve", help="approve (or reject) a pending approval and continue the job")
    ap.add_argument("approval_id")
    ap.add_argument("--as", dest="person", required=True, help="person_id of the approver")
    ap.add_argument("--reject", action="store_true")
    ap.add_argument("--reason")
    rp = sub.add_parser("report", help="print a job's report")
    rp.add_argument("run_id")
    rp.add_argument("job_id")
    sm = sub.add_parser("sim", help="run a job through simulated days of events, failures and restarts")
    sm.add_argument("--project", default="alpha")
    sm.add_argument("--job", required=True)
    sm.add_argument("--events", default="standard_week", help="comma-separated event streams in data/<project>/events/")
    sm.add_argument("--until", default="day 10 17:00")
    sm.add_argument("--via", choices=["mcp", "direct"], default="direct")
    sm.add_argument("--auto-approve", action="store_true")
    rs = sub.add_parser("resume", help="continue a simulated run (e.g. after stopping the process)")
    rs.add_argument("--run", required=True)
    rs.add_argument("--until", default="day 10 17:00")
    dm = sub.add_parser("demo", help="run the two showcase jobs on Project Alpha (approvals given automatically)")
    dm.add_argument("--offline", action="store_true", help="use ready-made plans instead of the planner LLM")
    dm.add_argument("--via", choices=["mcp", "direct"], default="mcp", help="how specialists are called")
    ch = sub.add_parser("cache", help="export or import cached model answers (data/llm_cache.jsonl)")
    ch.add_argument("action", choices=["export", "import"])
    isch = sub.add_parser("import-schedule", help="replace data/<project>/schedule.csv with a Primavera P6 .xer export")
    isch.add_argument("project")
    isch.add_argument("file", help="path to the .xer file")
    ipo = sub.add_parser("import-pos", help="replace data/<project>/purchase_orders.csv with a CSV export from your ERP")
    ipo.add_argument("project")
    ipo.add_argument("file", help="path to the CSV export")
    ipo.add_argument("--map", required=True, help='our field=their column, comma-separated, e.g. '
                     '"po_number=PO No,item_id=Item,vendor_id=Supplier,amount_usd=Total,issued=Order Date,promised_date=Due"')
    npj = sub.add_parser("new-project", help="create data/<name>/ from a blank, valid template to fill with your own documents")
    npj.add_argument("name", help="lowercase letters, digits and _ only")
    args = p.parse_args()
    if args.cmd == "new-project":
        return _new_project(args.name)
    if args.cmd in ("import-schedule", "import-pos"):
        from pathlib import Path
        from amber import importers, project_data
        from scripts import validate_data
        try:
            root = project_data.project_dir(args.project)  # rejects names that could leave data/
            if args.cmd == "import-schedule":
                msgs = importers.import_schedule(root, Path(args.file))
            else:
                mapping = dict(p.split("=", 1) for p in args.map.split(",") if "=" in p)
                msgs = importers.import_pos(root, Path(args.file), {k.strip(): v.strip() for k, v in mapping.items()})
        except (OSError, ValueError) as e:
            print(f"import failed, nothing changed: {e}")
            return 1
        problems = validate_data.check(args.project)
        print("\n".join(msgs + (["now fix:"] + problems if problems else ["project validates OK"])))
        return 1 if problems else 0
    if args.cmd == "demo":
        return _demo_cli(args)
    if args.cmd in ("sim", "resume"):
        return _sim_cli(args)
    if args.cmd in ("run", "approve", "report"):
        return _job_cli(args)
    if args.cmd == "specialist":
        import importlib
        from pathlib import Path
        core = importlib.import_module(f"specialists.{args.name}.core")  # name restricted by `choices`
        inp = (core.Input.model_validate_json(Path(args.input_file).read_text(encoding="utf-8"))
               if args.input_file else core.demo_input(args.project))
        print(core.run(inp).model_dump_json(indent=2))
        return 0
    if args.cmd == "doctor":
        return doctor()
    if args.cmd == "migrate":
        from amber.core import db
        from specialists import common
        with db.connect() as conn:
            db.migrate(conn)
            added = common.import_cache(conn) if common.CACHE_FILE.exists() else 0
        print(f"database schema up to date; {added} cached model answers loaded from {common.CACHE_FILE.name}")
        return 0
    if args.cmd == "cache":
        from amber.core import db
        from specialists import common
        with db.connect() as conn:
            db.migrate(conn)
            if args.action == "export":
                print(f"{common.export_cache(conn)} cached answers written to {common.CACHE_FILE}")
            else:
                print(f"{common.import_cache(conn)} new cached answers loaded from {common.CACHE_FILE}")
        return 0
    if args.cmd == "log":
        from amber.core import db, log
        with db.connect() as conn:
            print("\n".join(log.render(conn, args.run_id, args.job)))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
