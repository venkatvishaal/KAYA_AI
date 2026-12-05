"""Idempotent side effects: the outbox pattern (docs/DESIGN.md §3, SECURITY.md §3).

Every side effect runs through `execute`. Guarantees:
- the same idempotency key never takes effect twice in a run, even across crashes and processes;
- irreversible actions (and external ones unless the job allows them) need an approval bound to the key.
"""
import hashlib
import json
from datetime import datetime
from typing import Any, Callable

import psycopg
from psycopg.types.json import Jsonb

from amber import config
from amber.core import approvals, store
from amber.schemas import Risk

Fn = Callable[[dict], dict]
Verify = Callable[[dict], dict | None]   # returns the result if the effect already happened, else None


class ApprovalRequired(Exception):
    pass


class ActionBusy(Exception):
    """Another process is executing this exact action right now."""


class ActionGaveUp(Exception):
    """Too many failed attempts; a person must look at it."""


class SimulatedCrash(BaseException):
    """Raised by the simulator's kill switch; BaseException so no `except Exception` swallows it."""


_CRASH_AFTER_INTENT: set[tuple[str, str]] = set()


def crash_after_next_intent(run_id: str, action_type: str) -> None:
    """Simulator only: the next `action_type` in this run dies right after ActionIntended, before its effect."""
    _CRASH_AFTER_INTENT.add((run_id, action_type))


def _norm(v: Any) -> Any:
    if isinstance(v, str):
        return " ".join(v.split()).casefold()
    if isinstance(v, dict):
        return {k: _norm(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_norm(x) for x in v]
    return v


def idem_key(job_id: str, action_type: str, target: str, key_fields: dict) -> str:
    raw = json.dumps([job_id, action_type, _norm(target), _norm(key_fields)], sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def needs_approval(risk: Risk, preapproved_external: bool) -> bool:
    return risk == Risk.irreversible or (risk == Risk.external and not preapproved_external)


def execute(conn: psycopg.Connection, run_id: str, job_id: str, action_type: str, target: str,
            payload: dict, key_fields: dict, fn: Fn, *, risk: Risk | str, sim_time: datetime,
            approval_id: str | None = None, preapproved_external: bool = False,
            verify: Verify | None = None) -> dict:
    key = idem_key(job_id, action_type, target, key_fields)
    return run_keyed(conn, run_id, job_id, key, action_type, target, payload, fn, risk=Risk(risk),
                     sim_time=sim_time, approval_id=approval_id,
                     preapproved_external=preapproved_external, verify=verify)


def run_keyed(conn, run_id, job_id, key, action_type, target, payload, fn, *, risk: Risk,
              sim_time, approval_id=None, preapproved_external=False, verify=None) -> dict:
    if needs_approval(risk, preapproved_external) and not (
            approval_id and approvals.is_approved(conn, run_id, approval_id, key)):
        raise ApprovalRequired(f"{action_type} on {target} needs an approval bound to this action")

    lock = f"{run_id}|{key}"
    # Session lock: released by Postgres automatically if this process dies mid-action.
    if not conn.execute("SELECT pg_try_advisory_lock(hashtextextended(%s, 0)) AS ok", (lock,)).fetchone()["ok"]:
        raise ActionBusy(key)
    try:
        row = conn.execute("SELECT * FROM actions WHERE run_id = %s AND idem_key = %s", (run_id, key)).fetchone()
        if row and row["status"] == "completed":
            return row["result"]
        if row and verify is not None:
            # An earlier attempt may have taken effect before a crash or error: check before redoing it.
            found = verify(payload)
            if found is not None:
                _complete(conn, run_id, job_id, key, action_type, target, found, sim_time, recovered=True)
                return found
        if row and row["attempts"] >= config.ACTION_MAX_ATTEMPTS:
            raise ActionGaveUp(f"{action_type} on {target} failed {row['attempts']} times")
        with conn.transaction():
            if row is None:
                conn.execute(
                    "INSERT INTO actions (run_id, idem_key, job_id, action_type, target, payload, status,"
                    " approval_id, attempts, risk, preapproved) VALUES (%s,%s,%s,%s,%s,%s,'intended',%s,1,%s,%s)",
                    (run_id, key, job_id, action_type, target, Jsonb(payload), approval_id, risk.value,
                     preapproved_external))
            else:
                conn.execute("UPDATE actions SET status = 'intended', attempts = attempts + 1, updated = now()"
                             " WHERE run_id = %s AND idem_key = %s", (run_id, key))
            store.append(conn, run_id, job_id, "ActionIntended",
                         {"key": key, "action": action_type, "target": target, "approval_id": approval_id,
                          "attempt": (row["attempts"] + 1) if row else 1}, sim_time)
        if (run_id, action_type) in _CRASH_AFTER_INTENT:
            _CRASH_AFTER_INTENT.discard((run_id, action_type))
            raise SimulatedCrash(f"simulated crash after intent: {action_type}")
        try:
            result = fn(payload)
        except Exception as e:
            with conn.transaction():
                conn.execute("UPDATE actions SET status = 'failed', updated = now()"
                             " WHERE run_id = %s AND idem_key = %s", (run_id, key))
                store.append(conn, run_id, job_id, "ActionFailed",
                             {"key": key, "action": action_type, "target": target,
                              "error": f"{type(e).__name__}: {str(e)[:200]}"}, sim_time)
            raise
        _complete(conn, run_id, job_id, key, action_type, target, result, sim_time, recovered=False)
        return result
    finally:
        conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (lock,))


def _complete(conn, run_id, job_id, key, action_type, target, result, sim_time, recovered: bool) -> None:
    with conn.transaction():
        conn.execute("UPDATE actions SET status = 'completed', result = %s, updated = now()"
                     " WHERE run_id = %s AND idem_key = %s", (Jsonb(result), run_id, key))
        store.append(conn, run_id, job_id, "ActionCompleted",
                     {"key": key, "action": action_type, "target": target, "recovered": recovered}, sim_time)


def pending_actions(conn: psycopg.Connection, run_id: str) -> list[dict]:
    return list(conn.execute("SELECT * FROM actions WHERE run_id = %s AND status IN ('intended', 'failed')"
                             " ORDER BY updated", (run_id,)))


def recover(conn: psycopg.Connection, run_id: str, handlers: dict[str, tuple[Fn, Verify | None]],
            sim_time: datetime) -> dict[str, dict | str]:
    """After a restart: finish every action that was intended but not completed, exactly once."""
    out: dict[str, dict | str] = {}
    for row in pending_actions(conn, run_id):
        if row["action_type"] not in handlers:
            out[row["idem_key"]] = "no handler"
            continue
        fn, verify = handlers[row["action_type"]]
        try:
            out[row["idem_key"]] = run_keyed(
                conn, run_id, row["job_id"], row["idem_key"], row["action_type"], row["target"], row["payload"],
                fn, risk=Risk(row["risk"]), sim_time=sim_time, approval_id=row["approval_id"],
                preapproved_external=row["preapproved"], verify=verify)
        except (ApprovalRequired, ActionBusy, ActionGaveUp) as e:
            out[row["idem_key"]] = f"{type(e).__name__}: {e}"
        except Exception as e:  # handler failed again; it stays 'failed' and is retried next recovery
            out[row["idem_key"]] = f"failed: {type(e).__name__}: {str(e)[:100]}"
    return out
