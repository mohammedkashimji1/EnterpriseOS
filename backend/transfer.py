"""Restore a verified EnterpriseOS snapshot into a fresh PostgreSQL schema."""

import argparse
import getpass
import os
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from . import db, recovery
from .cloud import postgres_url


def transfer(snapshot, key, engine):
    if engine.dialect.name != "postgresql":
        raise ValueError("Destination must be PostgreSQL.")
    if not recovery.PATTERN.fullmatch(snapshot.name) or snapshot.suffix != ".eos":
        raise ValueError("Select an encrypted EnterpriseOS snapshot.")
    with TemporaryDirectory() as folder:
        source = Path(folder) / "source.db"
        recovery.open_backup(snapshot, key, source)
        # Upgrade only the private working copy. Never edit the supplied files.
        staging = db.engine_for("sqlite:///" + source.as_posix())
        try:
            db.migrate(staging)
        finally:
            staging.dispose()
        recovery.inspect_copy(source)
        uri = source.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as src, engine.begin() as dest:
            dest.exec_driver_sql("SELECT pg_advisory_xact_lock(7152026)")
            if inspect(dest).get_table_names():
                raise ValueError("Destination schema is not empty. No data imported.")
            db.apply_migrations(dest)
            dest.exec_driver_sql("DELETE FROM companies WHERE id='home'")
            totals = {}
            schema = inspect(dest)
            for table in recovery.ORDER:
                # Both table names and columns come from our freshly installed schema.
                columns = [item["name"] for item in schema.get_columns(table)]
                selection = ",".join(columns)
                placeholders = ",".join(":" + col for col in columns)
                insert = text(f"INSERT INTO {table} ({selection}) VALUES ({placeholders})")
                rows = src.execute(f"SELECT {selection} FROM {table}")
                count = 0
                while batch := rows.fetchmany(250):
                    records = [dict(zip(columns, row, strict=True)) for row in batch]
                    for row in records:
                        if table == "users":
                            row.update(activation_hash=None, activation_until=0)
                        if table in ("org_orders", "org_receipts"):
                            for column in ("due", "delivered_on"):
                                if row.get(column):
                                    row[column] = date.fromisoformat(row[column])
                    dest.execute(insert, records)
                    count += len(records)
                if dest.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one() != count:
                    raise ValueError("Row counts do not match. Import cancelled.")
                totals[table] = count
            recovery.initialize_key(dest)
            return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--import-into-empty-schema", action="store_true", required=True)
    args = parser.parse_args()
    url = os.environ.get("DATABASE_URL_UNPOOLED") or getpass.getpass("Direct database URL (hidden): ")
    engine = db.engine_for(postgres_url(url.strip()), hosted=True)
    try:
        counts = transfer(args.snapshot, getpass.getpass("Backup key (hidden): ").strip(), engine)
    except (ValueError, OSError, sqlite3.Error, SQLAlchemyError):
        parser.exit(1, "Import stopped. Check the backup pair, key, TLS connection and empty target.\n")
    finally:
        engine.dispose()
    print(f"Imported {sum(counts.values())} rows across {len(counts)} tables.")
    print("Sign in, save the new backup key and regenerate recovery and invitation codes.")


if __name__ == "__main__":
    main()
