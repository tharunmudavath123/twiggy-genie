"""Single transactional boundary for SQLite development and pooled PostgreSQL."""

import os, re, sqlite3
from contextlib import contextmanager

url = os.getenv("DATABASE_URL")
if os.getenv("REQUIRE_POSTGRES") == "1" and not url:
    raise RuntimeError(
        "DATABASE_URL is required. Refusing to start with temporary storage."
    )
if url and not url.startswith(("postgres://", "postgresql://")):
    raise RuntimeError("DATABASE_URL must be a PostgreSQL URI")
pool = None
if url:
    from psycopg_pool import ConnectionPool
    from psycopg.rows import dict_row

    class Row(dict):
        def __getitem__(self, k):
            return (
                tuple(self.values())[k]
                if isinstance(k, int)
                else super().__getitem__(k)
            )

    def rows(cur):
        make = dict_row(cur)
        return lambda values: Row(make(values))

    pool = ConnectionPool(
        url,
        min_size=1,
        max_size=6,
        timeout=10,
        kwargs={"row_factory": rows, "connect_timeout": 6},
        check=ConnectionPool.check_connection,
    )


class Pg:
    def __init__(self, con):
        self.con = con

    def execute(self, sql, args=()):
        # Application SQL is static. Values always use bound parameters.
        sql = re.sub(r"\buser\b", '"user"', sql).replace("?", "%s")
        return self.con.execute(sql, args)

    def executescript(self, script):
        for statement in script.split(";"):
            if statement.strip():
                self.execute(
                    statement.replace(
                        "id INTEGER PRIMARY KEY", "id SERIAL PRIMARY KEY"
                    ).replace(" REAL", " DOUBLE PRECISION")
                )


@contextmanager
def db():
    if pool:
        with pool.connection() as con:
            with con.transaction():
                # Preserve SQLite write ordering, including group edits across users.
                con.execute("SELECT pg_advisory_xact_lock(802618)")
                yield Pg(con)
        return
    con = sqlite3.connect(os.getenv("DB", "twiggy.db"), timeout=8)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        with con:
            con.execute("BEGIN IMMEDIATE")
            yield con
    finally:
        con.close()
