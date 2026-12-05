"""PostgreSQL connection and migrations (DECISIONS D12)."""
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from amber import config

SCHEMA = Path(__file__).with_name("schema.sql")


def connect(url: str | None = None) -> psycopg.Connection:
    """Autocommit connection; use `with conn.transaction():` for atomic groups."""
    url = url or config.DATABASE_URL
    if not url:
        raise RuntimeError("DATABASE_URL is not set in .env")
    return psycopg.connect(url, autocommit=True, row_factory=dict_row, connect_timeout=10)


def migrate(conn: psycopg.Connection) -> None:
    # One transaction-scoped lock so two processes starting together don't race on DDL.
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('amber_migrate'))")
        conn.execute(SCHEMA.read_text(encoding="utf-8"))
