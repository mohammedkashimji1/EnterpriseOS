"""Portable, verified SQLite copies of the active business tables on either engine."""

import argparse
import asyncio
import getpass
import hashlib
import logging
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
from contextlib import asynccontextmanager, closing
from datetime import datetime
from pathlib import Path
from threading import Lock
from uuid import uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import Request
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from . import access
from .contracts import Confirm, Model, Name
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
        "org_sale_lines",
        "org_movements",
        "org_movement_lines",
        "org_return_checks",
        "org_damage_actions",
        "org_contacts",
        "org_bills",
        "org_customer_credits",
        "org_refunds",
        "org_payments",
        "org_payment_reversals",
        "org_attendance",
        "org_payroll",
        "org_expenses",
        "org_counts",
        "org_count_losses",
        "org_found_issues",
    ]
)
PATTERN = re.compile(
    r"^(daily|manual)-\d{8}-\d{6}-(?:[a-f0-9]{12}-)?[a-f0-9]{8}\.(?:sqlite|eos)$"
)


HEADER = b"EnterpriseOS-backup-v1\0"


def initialize_key(c):
    c.execute(
        text("""INSERT INTO backup_key(singleton,encoded) VALUES(1,:code)
                 ON CONFLICT(singleton) DO NOTHING"""),
        {"code": secrets.token_hex(32)},
    )


def open_backup(path, key, output):
    expected = path.with_suffix(".sha256").read_text(encoding="ascii").strip()
    if digest(path) != expected:
        raise ValueError("Backup checksum mismatch.")
    if path.suffix == ".sqlite":
        shutil.copyfile(path, output)
    else:
        data = path.read_bytes()
        if not data.startswith(HEADER) or len(data) < len(HEADER) + 28:
            raise ValueError("Invalid backup format.")
        try:
            cipher = AESGCM(bytes.fromhex(key))
            payload = data[len(HEADER) :]
            plain = cipher.decrypt(
                payload[:12], payload[12:], HEADER + path.name.encode("ascii")
            )
        except (InvalidTag, ValueError) as exc:
            raise ValueError("Wrong backup key or damaged snapshot.") from exc
        output.write_bytes(plain)
    inspect_copy(output, legacy=path.suffix == ".sqlite")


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


def inspect_copy(path, legacy=False):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as c:
        if c.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("Damaged database.")
        if c.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Inconsistent references.")
        version = c.execute("SELECT MAX(version) FROM migrations").fetchone()[0]
        if version not in ((6,) if legacy else (9, 10, 11, 12, len(MIGRATIONS))):
            raise ValueError("Use the matching EnterpriseOS version to restore.")
        if not c.execute(
            "SELECT 1 FROM membership WHERE role='owner' AND active=1"
        ).fetchone():
            raise ValueError("No active owner in snapshot.")


def snapshots(folder, tag=None):
    if not folder.is_dir():
        return []
    return sorted(
        (
            p
            for p in folder.iterdir()
            if PATTERN.fullmatch(p.name)
            and (tag is None or f"-{tag}-" in p.name)
            and p.is_file() and not p.is_symlink()
            and p.with_suffix(".sha256").is_file() and not p.with_suffix(".sha256").is_symlink()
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
            p.suffix == ".eos" and p.name.startswith(stamp.strftime("daily-%Y%m%d-"))
            for p in snapshots(folder, tag)
        ):
            return None
        name = (
            ("manual" if manual else "daily")
            + stamp.strftime("-%Y%m%d-%H%M%S-")
            + tag
            + "-"
            + uuid4().hex[:8]
            + ".eos"
        )
        target = folder / name
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "snapshot.db"
            with transaction(engine) as source:
                if not source.exec_driver_sql(
                    "SELECT 1 FROM membership WHERE role='owner' AND active=1"
                ).first():
                    return None
                key = source.exec_driver_sql(
                    "SELECT encoded FROM backup_key WHERE singleton=1"
                ).scalar_one()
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
            # Plaintext staging lives outside the synced backup folder.
            nonce = secrets.token_bytes(12)
            ciphertext = AESGCM(bytes.fromhex(key)).encrypt(
                nonce, path.read_bytes(), HEADER + name.encode("ascii")
            )
            with tempfile.TemporaryDirectory(dir=folder) as stage:
                sealed = Path(stage) / name
                sealed.write_bytes(HEADER + nonce + ciphertext)
                sealed.with_suffix(".sha256").write_text(
                    digest(sealed), encoding="ascii"
                )
                check = Path(tmp) / "verified.db"
                open_backup(sealed, key, check)
                if digest(check) != digest(path):
                    raise ValueError("Backup verification failed.")
                os.replace(sealed.with_suffix(".sha256"), target.with_suffix(".sha256"))
                os.replace(sealed, target)
        return name


def recover(folder, name, key=""):
    if not PATTERN.fullmatch(name):
        raise ValueError("Select a snapshot name from the Backups page.")
    source = folder / name
    with GUARD, tempfile.TemporaryDirectory() as tmp:
        verified = Path(tmp) / "verified.db"
        open_backup(source, key, verified)
        new = folder.parent / "recovered"
        new.mkdir(parents=True, exist_ok=True)
        destination = new / (source.stem + "-" + uuid4().hex[:8] + ".db")
        with verified.open("rb") as src, destination.open("xb") as dest:
            shutil.copyfileobj(src, dest)
        if digest(destination) != digest(verified):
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


class SnapshotCheck(Model):
    name: Name
    company: Name


def verify_snapshot(folder, tag, name, key, company):
    """Inspect a listed encrypted backup without installing a recovery copy."""
    with GUARD:
        source = next((p for p in snapshots(folder, tag) if p.name == name and p.suffix == ".eos"), None)
        if source is None:
            raise Conflict("Select an encrypted snapshot from this installation and refresh the list.")
        with tempfile.TemporaryDirectory() as tmp:
            checked = Path(tmp) / "check.db"
            open_backup(source, key, checked)
            uri = checked.resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as c:
                included = c.execute("SELECT 1 FROM companies WHERE id=?", (company,)).fetchone()
                return dict(
                    name=source.name,
                    schema=c.execute("SELECT MAX(version) FROM migrations").fetchone()[0],
                    includes_company=bool(included),
                    products=c.execute(
                        "SELECT COUNT(*) FROM org_catalog WHERE org=?", (company,)
                    ).fetchone()[0] if included else None,
                )


def inventory(api):
    if api.state.archive:
        from .archive import operation
        return operation(api.state.archive.files, api.state.db)
    folder = api.state.backup_folder
    files = snapshots(folder, database_tag(api.state.db)) if folder else []
    return [dict(name=p.name, size=p.stat().st_size) for p in files]


def install(api):
    @api.post("/api/backups/verify", tags=["Recovery"])
    def verify(doc: SnapshotCheck, request: Request):
        """Check the stored snapshot with the installation key and discard the temporary copy."""
        with access.authorized(request, "backup") as (s, user):
            if doc.company != user["org"]:
                raise Conflict("Company changed. Refresh before verifying this snapshot.")
            folder = api.state.backup_folder
            if not folder and not api.state.archive:
                raise Conflict("Backup storage is not configured.")
            key = s.conn.exec_driver_sql("SELECT encoded FROM backup_key WHERE singleton=1").scalar_one()
        try:
            if api.state.archive:
                from .archive import operation
                return operation(api.state.archive.verify, api.state.db, doc.name, key, doc.company)
            return verify_snapshot(folder, database_tag(api.state.db), doc.name, key, doc.company)
        except Conflict:
            raise
        except (OSError, ValueError, sqlite3.Error) as exc:
            raise Conflict(
                "Could not verify this snapshot. Keep it and check the matching checksum, "
                "installation and app version. Try another snapshot or create a new one."
            ) from exc

    @api.get("/api/backups")
    def status(request: Request):
        with access.authorized(request, "backup"):
            folder = api.state.backup_folder
        try:
            files, error = inventory(api), api.state.backup_error
        except OSError:
            files, error = [], True
        return dict(
            enabled=bool(folder or api.state.archive), error=error, files=files,
            hosted=api.state.hosted,
        )

    @api.post("/api/backups", status_code=201)
    def backup(doc: Confirm, request: Request):
        with access.authorized(request, "backup"):
            folder = api.state.backup_folder
            if not folder and not api.state.archive:
                raise Conflict("Backup storage is not configured.")
        try:
            if api.state.archive:
                from .archive import operation
                name = operation(api.state.archive.save, api.state.db, True)
            else:
                name = capture(api.state.db, folder, True)
        except (OSError, ValueError, sqlite3.Error, SQLAlchemyError) as exc:
            raise Conflict("Backup failed. Check storage capacity and permissions.") from exc
        return {"name": name}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Recover a local backup to a separate file."
    )
    parser.add_argument("name")
    args = parser.parse_args()
    key = (
        getpass.getpass("Backup key (hidden): ").strip()
        if args.name.endswith(".eos")
        else ""
    )
    try:
        output = recover(DIRECTORY, args.name, key)
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Recovery failed. {exc}\n")
    print("Verified recovery copy created at", output)
