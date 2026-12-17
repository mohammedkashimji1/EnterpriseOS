"""Portable, verified SQLite copies of the active business tables on either engine."""

import argparse
import asyncio
import hashlib
import logging
import os
import re
import shutil
import sqlite3
import tempfile
from contextlib import asynccontextmanager, closing
from datetime import datetime
from pathlib import Path
from threading import Lock
from uuid import uuid4

from fastapi import Request
from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError

from . import access
from .contracts import Confirm
from .db import MIGRATIONS, ROOT, engine_for, migrate, transaction
from .schema import TABLES
from .service import IST, Conflict

DIRECTORY = ROOT / ".runtime" / "backups"
GUARD = Lock()
ORDER = (
    ["companies", "users", "membership", "events"]
    + ["org_" + name for name in TABLES]
    + [
        "journals",
        "org_builds",
        "org_requirements",
        "org_issues",
        "org_costs",
        "org_returns",
        "org_credits",
        "org_catalog",
        "org_opening_issues",
        "org_sales",
        "org_contacts",
        "org_bills",
        "org_payments",
        "org_attendance",
        "org_payroll",
        "org_expenses",
    ]
)
PATTERN = re.compile(
    r"^(daily|manual)-\d{8}-\d{6}-(?:[a-f0-9]{12}-)?[a-f0-9]{8}\.sqlite$"
)


def database_tag(engine):
    # Never expose a hostname, file path or database credentials in a filename.
    url = engine.url
    target = (
        url.drivername,
        url.host,
        url.port,
        url.database,
        url.query.get("options"),
    )
    return hashlib.sha256(repr(target).encode()).hexdigest()[:12]


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def verify(path):
    expected = path.with_suffix(".sha256").read_text(encoding="ascii").strip()
    if digest(path) != expected:
        raise ValueError("Backup checksum mismatch.")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as c:
        if c.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("Damaged database.")
        if c.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Inconsistent references.")
        if c.execute("SELECT MAX(version) FROM migrations").fetchone()[0] != len(
            MIGRATIONS
        ):
            raise ValueError("Use the matching EnterpriseOS version to restore.")
        if not c.execute(
            "SELECT 1 FROM membership WHERE role='owner' AND active=1"
        ).fetchone():
            raise ValueError("No active owner in snapshot.")


def snapshots(folder, tag=None):
    return sorted(
        (
            p
            for p in folder.glob("*.sqlite")
            if PATTERN.fullmatch(p.name)
            and (tag is None or f"-{tag}-" in p.name)
            and p.with_suffix(".sha256").is_file()
        ),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def capture(engine, folder, manual=False):
    folder = Path(folder)
    with GUARD:
        folder.mkdir(exist_ok=True, parents=True, mode=0o700)
        stamp = datetime.now(IST)
        tag = database_tag(engine)
        if not manual and any(
            p.name.startswith(stamp.strftime("daily-%Y%m%d-"))
            for p in snapshots(folder, tag)
        ):
            return None
        name = (
            ("manual" if manual else "daily")
            + stamp.strftime("-%Y%m%d-%H%M%S-")
            + tag
            + "-"
            + uuid4().hex[:8]
            + ".sqlite"
        )
        target = folder / name
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            path = Path(tmp) / name
            with transaction(engine) as source:
                if not source.exec_driver_sql(
                    "SELECT 1 FROM membership WHERE role='owner' AND active=1"
                ).first():
                    return None
                db = engine_for("sqlite:///" + path.as_posix())
                try:
                    migrate(db)
                    with transaction(db, True) as dest:
                        dest.exec_driver_sql("DELETE FROM companies WHERE id='home'")
                        for table in ORDER:
                            # Only compile identifiers from this version's empty destination schema.
                            columns = [
                                c["name"] for c in inspect(dest).get_columns(table)
                            ]
                            names = ",".join(columns)
                            markers = ",".join("?" for _ in columns)
                            result = source.exec_driver_sql(
                                f"SELECT {names} FROM {table}"
                            )
                            for batch in result.partitions(250):
                                values = []
                                for row in batch:
                                    record = list(row)
                                    if table == "users":
                                        record[columns.index("activation_hash")] = None
                                        record[columns.index("activation_until")] = 0
                                    values.append(
                                        tuple(
                                            v.isoformat()
                                            if hasattr(v, "isoformat")
                                            else v
                                            for v in record
                                        )
                                    )
                                dest.exec_driver_sql(
                                    f"INSERT INTO {table}({names}) VALUES ({markers})",
                                    values,
                                )
                finally:
                    db.dispose()
            path.with_suffix(".sha256").write_text(digest(path), encoding="ascii")
            verify(path)
            os.replace(path.with_suffix(".sha256"), target.with_suffix(".sha256"))
            os.replace(path, target)
        return name


def recover(folder, name):
    if not PATTERN.fullmatch(name):
        raise ValueError("Select a snapshot name from the Backups page.")
    source = folder / name
    with GUARD:
        verify(source)
        new = folder.parent / "recovered"
        new.mkdir(parents=True, exist_ok=True)
        destination = new / (source.stem + "-" + uuid4().hex[:8] + ".db")
        with source.open("rb") as src, destination.open("xb") as dest:
            shutil.copyfileobj(src, dest)
        if digest(destination) != digest(source):
            raise ValueError("Recovery copy verification failed.")
        return destination


@asynccontextmanager
async def scheduler(app, enabled):
    app.state.backup_error = False
    app.state.backup_folder = DIRECTORY if enabled else None

    async def daily():
        try:
            await asyncio.to_thread(capture, app.state.db, app.state.backup_folder)
            app.state.backup_error = False
        except Exception:
            app.state.backup_error = True
            logging.getLogger(__name__).exception("Automatic backup failed")

    async def periodic():
        while True:
            await daily()
            await asyncio.sleep(3600)

    task = asyncio.create_task(periodic()) if enabled else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            # A new installation may gain its first owner during a short session.
            await daily()


def install(api):
    @api.get("/api/backups")
    def status(request: Request):
        with access.authorized(request, "backup"):
            folder = api.state.backup_folder
            files = snapshots(folder, database_tag(api.state.db)) if folder else []
            return dict(
                enabled=bool(folder),
                error=api.state.backup_error,
                files=[dict(name=p.name, size=p.stat().st_size) for p in files],
            )

    @api.post("/api/backups", status_code=201)
    def backup(doc: Confirm, request: Request):
        with access.authorized(request, "backup"):
            folder = api.state.backup_folder
            if not folder:
                raise Conflict("Backups are disabled for this test instance.")
            try:
                name = capture(api.state.db, folder, True)
            except (OSError, ValueError, sqlite3.Error, SQLAlchemyError) as exc:
                raise Conflict(
                    "Backup failed. Check disk space and local permissions."
                ) from exc
        return {"name": name}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Recover a local backup to a separate file."
    )
    parser.add_argument("name")
    args = parser.parse_args()
    output = recover(DIRECTORY, args.name)
    print("Verified recovery copy created at", output)
