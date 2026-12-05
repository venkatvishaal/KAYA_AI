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
    args = p.parse_args()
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
        with db.connect() as conn:
            db.migrate(conn)
        print("database schema up to date")
        return 0
    if args.cmd == "log":
        from amber.core import db, log
        with db.connect() as conn:
            print("\n".join(log.render(conn, args.run_id, args.job)))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
