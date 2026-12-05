"""Read-only data for the dashboard (kept out of app.py so it can be tested without Streamlit)."""
from amber import project_data
from amber.core import log, store


def people(conn, run_id: str) -> list[dict]:
    pd = project_data.load(store.get_run(conn, run_id)["project"])
    return [{"person_id": p.person_id, "name": p.name, "role": p.role} for p in pd.people]


def event_streams(project: str) -> list[str]:
    return sorted(p.stem for p in (project_data.project_dir(project) / "events").glob("*.yaml"))


def timeline(conn, run_id: str, job_id: str | None = None) -> dict[str, list[str]]:
    """Log lines grouped by simulated day, skipping the noisiest internals."""
    days: dict[str, list[str]] = {}
    for line in log.render(conn, run_id, job_id):
        if "about to " in line or " started (" in line:
            continue
        label, rest = line.split("  ", 1)
        days.setdefault(label.rsplit(" ", 1)[0], []).append(f"{label.rsplit(' ', 1)[1]}  {rest}")
    return days


def findings(conn, run_id: str, job_id: str) -> list[dict]:
    from amber.conductor import report
    return [{"status": f.status, "confidence": round(f.confidence, 2), "finding": f.claim,
             "sources": "; ".join(f"{c.source_id}{' ' + c.locator if c.locator else ''}" for c in f.citations)}
            for f in report.build(conn, run_id, job_id).outcomes]


def mailbox(conn, run_id: str) -> dict[str, list[dict]]:
    rows = conn.execute("SELECT thread_id, direction, from_addr, sent_at, subject, body FROM mailbox_messages"
                        " WHERE run_id = %s ORDER BY thread_id, sent_at", (run_id,))
    threads: dict[str, list[dict]] = {}
    for r in rows:
        threads.setdefault(r["thread_id"], []).append(
            {**r, "sent_at": r["sent_at"].isoformat(sep=" ", timespec="minutes"), "untrusted": r["direction"] == "in"})
    return threads


def costs(conn, run_id: str, job_id: str) -> list[dict]:
    out = []
    for e in store.events_for(conn, run_id, job_id):
        if e.type == "PlanCreated":
            m = e.payload.get("llm") or {}
            out.append({"what": "planner", "model": m.get("model"), "cached": m.get("cached"),
                        "latency_ms": m.get("latency_ms"), "cost_usd": m.get("cost_usd", 0.0)})
        elif e.type == "SpecialistReturned":
            p = e.payload
            out.append({"what": f"specialist {p['specialist']}", "model": p["model"], "cached": None,
                        "latency_ms": p["latency_ms"], "cost_usd": p["cost_usd"]})
    return out
