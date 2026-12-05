"""Create the app role and database named in DATABASE_URL (.env).

Run once: python scripts/setup_db.py
Asks for the Postgres superuser password; it isn't stored anywhere.
"""
import getpass
import sys
from urllib.parse import urlparse

import psycopg
from psycopg import sql

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent))
from amber import config  # noqa: E402


def main() -> int:
    if not config.DATABASE_URL:
        print("DATABASE_URL is empty in .env")
        return 1
    u = urlparse(config.DATABASE_URL)
    role, password, db = u.username, u.password, u.path.lstrip("/")
    admin = input("Postgres superuser [postgres]: ").strip() or "postgres"
    admin_pw = getpass.getpass(f"Password for {admin}: ")

    try:
        conn = psycopg.connect(host=u.hostname, port=u.port or 5432, user=admin, password=admin_pw,
                               dbname="postgres", autocommit=True)
    except psycopg.OperationalError as e:
        print(f"Could not log in as '{admin}': {str(e).splitlines()[0][-80:]}")
        print("Use the superuser created when Postgres was installed (usually 'postgres') and its password.")
        return 1
    with conn:
        if conn.execute("select 1 from pg_roles where rolname = %s", (role,)).fetchone():
            conn.execute(sql.SQL("alter role {} with login password {}").format(
                sql.Identifier(role), sql.Literal(password)))
            print(f"role {role}: password updated")
        else:
            conn.execute(sql.SQL("create role {} with login password {}").format(
                sql.Identifier(role), sql.Literal(password)))
            print(f"role {role}: created")
        if conn.execute("select 1 from pg_database where datname = %s", (db,)).fetchone():
            print(f"database {db}: exists")
        else:
            conn.execute(sql.SQL("create database {} owner {}").format(sql.Identifier(db), sql.Identifier(role)))
            print(f"database {db}: created")
    print("Done. Check with: python -m amber doctor")
    return 0


if __name__ == "__main__":
    sys.exit(main())
