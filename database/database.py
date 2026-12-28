"""SQLite lifecycle. Use a transaction per logical operation."""
from contextlib import contextmanager, closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import os
import sys

HERE = Path(__file__).resolve().parent
def data_directory(resources, frozen, local):
    """Only packaged installations need a separate writable data root."""
    if not frozen:
        return resources
    if not local or not Path(local).is_absolute():
        raise OSError("Windows local application data folder unavailable.")
    return Path(local) / "HostelMessManager" / "database"


DB = data_directory(HERE, getattr(sys, "frozen", False), os.getenv("LOCALAPPDATA")) / "hostel_mess.db"
VERSION = 8
TABLES = ("users", "students", "menu", "attendance", "food_preparation",
          "food_wastage", "feedback", "attendance_corrections", "waste_corrections", "predictions", "feedback_requests")


@contextmanager
def connection(path, mode="rw"):
    uri = Path(path).resolve().as_uri() + "?mode=" + mode
    with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA recursive_triggers=ON")
        yield db


@contextmanager
def transaction(path=DB):
    """Require an existing database. Roll back if any operation fails."""
    with connection(path) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise


def schema_objects(db):
    return {tuple(row) for row in db.execute(
        "SELECT type,name,sql FROM sqlite_schema WHERE sql IS NOT NULL AND name NOT GLOB 'sqlite_*'")}


def scripts(version):
    files = ["schema.sql","v2.sql","v3.sql","v4.sql","v5.sql","v6.sql","v7.sql","v8.sql"][:version]
    return [(HERE / name).read_text(encoding="utf-8") for name in files]


def verify(db):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version not in (1, 2, 3, 4, 5, 6, 7, VERSION):
        raise sqlite3.DatabaseError("Unsupported schema version")
    with closing(sqlite3.connect(":memory:")) as reference:
        reference.execute("PRAGMA foreign_keys=ON")
        for script in scripts(version):
            reference.executescript(script)
        if schema_objects(db) != schema_objects(reference):
            raise sqlite3.DatabaseError("Schema mismatch. Manual review required.")
    if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute(
            "PRAGMA foreign_key_check").fetchone():
        raise sqlite3.DatabaseError("Database integrity check failed")


def apply_script(db, script):
    # executescript may implicitly commit, so execute complete statements individually.
    statement = ""
    for line in script.splitlines(True):
        statement += line
        if sqlite3.complete_statement(statement):
            db.execute(statement)
            statement = ""
    if statement.strip():
        raise sqlite3.DatabaseError("Incomplete schema")


def initialize(path=DB):
    path = Path(path).resolve()
    if path == DB:
        path.parent.mkdir(parents=True, exist_ok=True)
    marker = path.with_suffix(".installed")
    fresh = not path.exists()
    if fresh and (marker.exists() or (path == DB and any(
            (path.parent.parent / "backups").glob("hostel_mess_*.db")))):
        raise sqlite3.DatabaseError("Installed database missing. Restore a verified backup.")
    with connection(path, "rwc" if fresh else "rw") as db:
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if fresh and version == 0 and not db.execute("SELECT 1 FROM sqlite_schema").fetchone():
            for script in scripts(VERSION):
                apply_script(db, script)
        else:
            verify(db)
            if version < VERSION:
                # A separate reader copies the committed snapshot under our write reservation.
                backup(path)
                for script in scripts(VERSION)[version:]:
                    apply_script(db, script)
        if version != VERSION:
            db.execute(f"PRAGMA user_version={VERSION}")
            # Existing current databases already passed verification above.
            verify(db)
        db.commit()
    if not marker.exists():
        marker.touch(exist_ok=True)


def recover_copy(source, destination):
    """Copy into a NEW file only, then check the result before returning."""
    target = Path(destination)
    with connection(source, "ro") as original:
        verify(original)
        target.touch(exist_ok=False)
        try:
            with connection(target) as copy:
                original.backup(copy)
                verify(copy)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
    return target


def backup(path=DB):
    parent = Path(path).resolve().parent
    folder = (parent.parent if parent.name == "database" else parent) / "backups"
    folder.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    return recover_copy(path, folder / f"hostel_mess_{stamp}.db")


if __name__ == "__main__":
    initialize()


