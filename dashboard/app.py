"""Project manager dashboard: .venv\\Scripts\\streamlit run dashboard/app.py

Bound to 127.0.0.1 by .streamlit/config.toml (SECURITY.md §6.4). Vendor-written text is shown with st.text
(plain text, never rendered as markdown or HTML).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st  # noqa: E402

from amber import service  # noqa: E402
from amber.core import db  # noqa: E402
from dashboard import data  # noqa: E402

st.set_page_config(page_title="Amber Conductor", layout="wide")


@st.cache_resource
def _conn():
    c = db.connect()
    db.migrate(c)
    return c


conn = _conn()


def _run_safely(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except service.ServiceError as e:
        st.error(str(e))
    return None


# ---------- sidebar ----------
st.sidebar.title("Amber Conductor")
with st.sidebar.expander("New job", expanded=False):
    project = st.text_input("Project", "alpha")
    job_text = st.text_area("Job in plain English", height=100)
    try:
        streams = data.event_streams(project)
    except Exception:  # unknown project name typed in: no streams to offer
        streams = []
    chosen = st.multiselect("Simulate events (optional)", streams)
    until = st.text_input("Simulate until", "day 1 09:00") if chosen else None
    via = st.selectbox("Call specialists via", ["mcp", "direct"])
    if st.button("Start job", disabled=not job_text.strip()):
        st.caption("Planning uses one free-tier LLM call.")
        v = _run_safely(service.submit, conn, job_text, project, chosen or None, via, None, until)
        if v:
            st.session_state["run_id"], st.session_state["job_id"] = v["run_id"], v["job_id"]
            st.rerun()

runs = service.runs(conn)
if not runs:
    st.info("No runs yet. Start a job in the sidebar or with `python -m amber run`.")
    st.stop()
run_ids = [r["run_id"] for r in runs]
run_id = st.sidebar.selectbox("Run", run_ids, index=run_ids.index(st.session_state.get("run_id", run_ids[0]))
                              if st.session_state.get("run_id") in run_ids else 0,
                              format_func=lambda r: next(f"{x['created']}{' [sim]' if x['simulated'] else ''}  {x['job']}"
                                                         for x in runs if x["run_id"] == r))
jobs = service.jobs(conn, run_id)
jobs = [j for j in jobs if j != "SIM"]
if not jobs:
    st.info("This run has no jobs.")
    st.stop()
job_id = st.sidebar.selectbox("Job", jobs, index=jobs.index(st.session_state["job_id"])
                              if st.session_state.get("job_id") in jobs else 0)
ppl = data.people(conn, run_id)
me = st.sidebar.selectbox("Acting as", [p["person_id"] for p in ppl],
                          format_func=lambda pid: next(f"{p['person_id']} {p['name']} ({p['role']})" for p in ppl
                                                       if p["person_id"] == pid))
if next(r for r in runs if r["run_id"] == run_id)["simulated"]:
    target = st.sidebar.text_input("Advance simulated clock to", "day 10 17:00")
    if st.sidebar.button("Advance clock"):
        _run_safely(service.advance_clock, conn, run_id, target)
        st.rerun()
if st.sidebar.button("Refresh"):
    st.rerun()

# ---------- header ----------
view = service.job_view(conn, run_id, job_id)
st.subheader(view["job"])
c1, c2, c3 = st.columns([2, 1, 1])  # status labels like "waiting_approval" need the room
c1.metric("Status", view["status"].replace("_", " "))
c2.metric("Pending approvals", len(view["pending_approvals"]))
c3.metric("Sim time", view["sim_label"] or "-")
st.write(view["summary"])

tabs = st.tabs(["Overview", "Approvals", "Plan", "Timeline", "Findings", "Mailbox", "Cost"])

with tabs[0]:
    st.markdown("**Open items**")
    for item in view["open_items"] or ["none"]:
        st.text(f"- {item}")
    for q in view["questions"]:
        st.warning(f"Question: {q['text']}")
        ans = st.text_input("Your answer", key=f"ans-{q['question_id']}")
        if st.button("Send answer", key=f"send-{q['question_id']}", disabled=not ans):
            _run_safely(service.answer, conn, run_id, job_id, q["question_id"], ans)
            st.rerun()

with tabs[1]:
    mine = [a for a in view["pending_approvals"] if a["routed_to"] == me]
    if len(mine) > 1 and st.button(f"Approve all {len(mine)} routed to {me}"):
        for a in mine:
            _run_safely(service.decide, conn, a["approval_id"], me, True, "batch approve")
        st.rerun()
    for a in view["pending_approvals"] or []:
        with st.container(border=True):
            amount = f"USD {a['amount_usd']:,.0f}" if a["amount_usd"] is not None else "no amount"
            st.markdown(f"**{a['approval_id']}**: routed to **{a['routed_to']}** ({a['role']}), {amount}")
            st.caption(a["route_reason"] or "")
            for part in a["summary"].split(" | "):
                st.text(part)
            if a["routed_to"] == me:
                reason = st.text_input("Reason", key=f"r-{a['approval_id']}")
                b1, b2 = st.columns(2)
                if b1.button("Approve", key=f"ok-{a['approval_id']}", type="primary"):
                    _run_safely(service.decide, conn, a["approval_id"], me, True, reason)
                    st.rerun()
                if b2.button("Reject", key=f"no-{a['approval_id']}"):
                    _run_safely(service.decide, conn, a["approval_id"], me, False, reason)
                    st.rerun()
            else:
                st.caption(f"Only {a['routed_to']} can decide this. Switch 'Acting as' in the sidebar.")
    if not view["pending_approvals"]:
        st.write("Nothing waiting for approval.")

with tabs[2]:
    st.dataframe(view["steps"], use_container_width=True, hide_index=True)

with tabs[3]:
    for day, lines in data.timeline(conn, run_id, job_id).items():
        with st.expander(day, expanded=True):
            st.text("\n".join(lines))

with tabs[4]:
    st.dataframe(data.findings(conn, run_id, job_id), use_container_width=True, hide_index=True)

with tabs[5]:
    st.caption("Messages from vendors are untrusted text: shown as plain text and never followed as instructions.")
    for thread, msgs in data.mailbox(conn, run_id).items():
        with st.expander(f"{thread} ({len(msgs)})"):
            for m in msgs:
                st.markdown(f"`{m['sent_at']}` **{'IN (untrusted)' if m['untrusted'] else 'OUT'}** from `{m['from_addr']}`")
                st.text(f"{m['subject']}\n\n{m['body']}")

with tabs[6]:
    rows = data.costs(conn, run_id, job_id)
    st.dataframe(rows, use_container_width=True, hide_index=True)
    st.caption(f"Total: USD {sum(r['cost_usd'] or 0 for r in rows):.4f} (free tier)")
