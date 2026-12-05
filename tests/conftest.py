from datetime import date, datetime

import pytest

SIM_START = date(2026, 12, 7)


def sim(day: int, hh: int = 9, mm: int = 0) -> datetime:
    return datetime(2026, 12, 6 + day, hh, mm)


@pytest.fixture(scope="session")
def _db_ready():
    from amber.core import db
    try:
        conn = db.connect()
    except Exception as e:  # no Postgres: DB tests are skipped, not failed
        pytest.skip(f"database not available: {type(e).__name__}")
    db.migrate(conn)
    conn.close()


@pytest.fixture
def conn(_db_ready):
    from amber.core import db
    c = db.connect()
    yield c
    c.close()


@pytest.fixture
def run_id(conn):
    from amber.core import store
    return store.new_run(conn, "alpha", SIM_START, note="pytest")
