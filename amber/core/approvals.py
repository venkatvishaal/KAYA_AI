"""Approval queue with authority limits and leave/delegate routing (docs/DESIGN.md §2, §8; SECURITY.md §3).

An approval is bound to exactly one idempotency key, so it can't be reused for another action.
"""
import secrets
from datetime import date, datetime

import psycopg

from amber.core import store
from amber.schemas import Person


class NoApproverAvailable(Exception):
    pass


class ApprovalError(Exception):
    pass


def on_leave(person: Person, day: date) -> bool:
    return any(p.start <= day <= p.end for p in person.leave)


def route(people: list[Person], limits: dict[str, float], amount_usd: float | None,
          day: date) -> tuple[str, str, str]:
    """Return (required_role, person_id, reason). Lowest role whose limit covers the amount;
    if that person is on leave, follow delegates to someone present with enough authority."""
    amount = amount_usd or 0.0
    roles = sorted((r for r, lim in limits.items() if lim > 0 and lim >= amount), key=lambda r: limits[r])
    if not roles:
        raise NoApproverAvailable(f"no role may approve USD {amount:,.0f}")
    role = roles[0]
    by_id = {p.person_id: p for p in people}
    first = next((p for p in people if p.role == role), None)
    if first is None:
        raise NoApproverAvailable(f"nobody holds role {role}")
    person, seen, hops = first, set(), []
    while True:
        if not on_leave(person, day) and limits.get(person.role, 0) >= amount:
            reason = f"{role} limit covers USD {amount:,.0f}"
            if hops:
                reason += "; " + "; ".join(hops)
            return role, person.person_id, reason
        seen.add(person.person_id)
        why = "on leave" if on_leave(person, day) else "limit too low"
        nxt = by_id.get(person.delegate) if person.delegate else None
        if nxt is None or nxt.person_id in seen:
            raise NoApproverAvailable(f"{person.person_id} {why} on {day} and no usable delegate")
        hops.append(f"{person.person_id} {why} on {day}, routed to delegate {nxt.person_id}")
        person = nxt


def request(conn: psycopg.Connection, run_id: str, job_id: str, idem_key: str, summary: str,
            amount_usd: float | None, people: list[Person], limits: dict[str, float],
            sim_time: datetime) -> str:
    """Create (or return the existing) approval request for one action. Idempotent per key."""
    existing = conn.execute("SELECT approval_id FROM approvals WHERE run_id = %s AND idem_key = %s",
                            (run_id, idem_key)).fetchone()
    if existing:
        return existing["approval_id"]
    role, person_id, reason = route(people, limits, amount_usd, sim_time.date())
    approval_id = f"apr-{secrets.token_hex(4)}"
    with conn.transaction():
        conn.execute(
            "INSERT INTO approvals (approval_id, run_id, job_id, idem_key, summary, amount_usd, requested_role,"
            " routed_to, route_reason, status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending')",
            (approval_id, run_id, job_id, idem_key, summary, amount_usd, role, person_id, reason))
        store.append(conn, run_id, job_id, "ApprovalRequested",
                     {"approval_id": approval_id, "key": idem_key, "summary": summary, "amount_usd": amount_usd,
                      "role": role, "routed_to": person_id, "reason": reason}, sim_time)
    return approval_id


def _decide(conn, approval_id: str, decided_by: str, approve: bool, sim_time: datetime, reason: str | None) -> None:
    with conn.transaction():
        row = conn.execute("SELECT * FROM approvals WHERE approval_id = %s FOR UPDATE", (approval_id,)).fetchone()
        if row is None:
            raise ApprovalError(f"unknown approval {approval_id}")
        if row["status"] != "pending":
            raise ApprovalError(f"approval {approval_id} is already {row['status']}")
        if decided_by != row["routed_to"]:
            raise ApprovalError(f"{decided_by} may not decide {approval_id}; it is routed to {row['routed_to']}")
        status = "approved" if approve else "rejected"
        conn.execute("UPDATE approvals SET status = %s, decided_by = %s, reason = %s, decided = now()"
                     " WHERE approval_id = %s", (status, decided_by, reason, approval_id))
        store.append(conn, row["run_id"], row["job_id"], "ApprovalGranted" if approve else "ApprovalRejected",
                     {"approval_id": approval_id, "key": row["idem_key"], "by": decided_by, "reason": reason},
                     sim_time)


def approve(conn, approval_id: str, decided_by: str, sim_time: datetime, reason: str | None = None) -> None:
    _decide(conn, approval_id, decided_by, True, sim_time, reason)


def reject(conn, approval_id: str, decided_by: str, sim_time: datetime, reason: str | None = None) -> None:
    _decide(conn, approval_id, decided_by, False, sim_time, reason)


def list_pending(conn: psycopg.Connection, run_id: str, job_id: str | None = None) -> list[dict]:
    if job_id is None:
        return list(conn.execute("SELECT * FROM approvals WHERE run_id = %s AND status = 'pending'"
                                 " ORDER BY created", (run_id,)))
    return list(conn.execute("SELECT * FROM approvals WHERE run_id = %s AND job_id = %s AND status = 'pending'"
                             " ORDER BY created", (run_id, job_id)))


def find(conn: psycopg.Connection, run_id: str, idem_key: str) -> dict | None:
    return conn.execute("SELECT * FROM approvals WHERE run_id = %s AND idem_key = %s", (run_id, idem_key)).fetchone()


def is_approved(conn: psycopg.Connection, run_id: str, approval_id: str, idem_key: str) -> bool:
    row = conn.execute("SELECT 1 FROM approvals WHERE approval_id = %s AND run_id = %s AND idem_key = %s"
                       " AND status = 'approved'", (approval_id, run_id, idem_key)).fetchone()
    return row is not None
