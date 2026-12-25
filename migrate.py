"""Offline, one-way import. Requires stopped writers, a SQLite file and an empty target."""

import os, sqlite3, sys
from pathlib import Path
from datetime import datetime, timezone


def migrate(path):
    if not os.environ.get("DATABASE_URL"):
        raise SystemExit("Set DATABASE_URL to an empty PostgreSQL target")
    if not path.is_file():
        raise SystemExit("Expected an existing SQLite database")
    from commerce import db

    tables = [
        "users",
        "sessions",
        "orders",
        "events",
        "invites",
        "contributions",
        "tastes",
        "transcript",
    ]
    backup = path.with_suffix(
        ".backup-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + ".db"
    )
    backup.touch(mode=0o600, exist_ok=False)
    source = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    copy = sqlite3.connect(backup)
    source.backup(copy)
    source.close()
    if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise SystemExit("Backup integrity check failed")
    with db() as dest:
        if any(
            dest.execute(f"SELECT 1 FROM {name} LIMIT 1").fetchone() for name in tables
        ):
            raise SystemExit("Target is not empty")
        for name in tables:
            cols = [r[1] for r in copy.execute(f"PRAGMA table_info({name})")]
            if not cols:
                continue
            permitted = {
                r[0]
                for r in dest.execute(
                    "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=?",
                    (name,),
                )
            }
            if not set(cols) <= permitted:
                raise ValueError("Schema mismatch")
            for row in copy.execute(f"SELECT * FROM {name}"):
                dest.execute(
                    "INSERT INTO "
                    + name
                    + " ("
                    + ",".join(cols)
                    + ") VALUES ("
                    + ",".join("?" for _ in cols)
                    + ")",
                    row,
                )
            count = dest.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            if count != copy.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]:
                raise ValueError("Count mismatch")
            print(name, count)
        dest.execute(
            "SELECT setval('users_id_seq',coalesce(max(id),1),count(*)>0) FROM users"
        )
    copy.close()
    print("Verified source backup", backup)


if __name__ == "__main__":
    migrate(Path(sys.argv[1]).resolve())
