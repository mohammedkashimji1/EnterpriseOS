"""Private Blob storage for encrypted recovery files. No plaintext leaves the worker."""

import logging
import tempfile
from datetime import datetime
from pathlib import Path

from . import recovery
from .db import transaction
from .service import IST, Conflict

MAX_BYTES = 50_000_000
DAILY = 7
MANUAL = 5


class Archive:
    def __init__(self, client=None):
        self.client = client

    @property
    def blobs(self):
        if self.client is None:
            from vercel.blob import sync
            return sync
        return self.client

    @staticmethod
    def prefix(engine):
        return "enterpriseos/" + recovery.database_tag(engine) + "/"

    def files(self, engine):
        prefix = self.prefix(engine)
        entries = {x.pathname.removeprefix(prefix): x.size
                   for x in self.blobs.query_blobs(prefix=prefix)
                   if x.pathname.startswith(prefix)}
        files = [
            dict(name=name, size=size)
            for name, size in entries.items()
            if recovery.PATTERN.fullmatch(name) and name.endswith(".eos")
            and "-" + recovery.database_tag(engine) + "-" in name
            and entries.get(name[:-4] + ".sha256") == 64
        ]
        return sorted(files, key=lambda f: f["name"].split("-", 1)[1], reverse=True)

    def verify(self, engine, name, key, company):
        entry = next((f for f in self.files(engine) if f["name"] == name), None)
        if not entry or not 0 < entry["size"] <= MAX_BYTES:
            raise Conflict("Select a matching encrypted backup and refresh the list.")
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / name
            for path in (target, target.with_suffix(".sha256")):
                data = self.blobs.get_blob(self.prefix(engine) + path.name, access="private")
                path.write_bytes(data.body)
            return recovery.verify_snapshot(target.parent, recovery.database_tag(engine),
                                            name, key, company)

    def save(self, engine, manual=False):
        # One uploader across concurrent serverless workers. No sessions are copied.
        with transaction(engine) as lock:
            if lock.dialect.name == "postgresql":
                if not lock.exec_driver_sql("SELECT pg_try_advisory_xact_lock(7152030)").scalar():
                    raise Conflict("Another snapshot is in progress.")
            files = self.files(engine)
            today = datetime.now(IST).strftime("daily-%Y%m%d-")
            if not manual and any(f["name"].startswith(today) for f in files):
                return None
            if manual and sum(f["name"].startswith("manual-") for f in files) >= MANUAL:
                raise Conflict("Five manual backups are stored. Archive an older pair before making another.")
            with tempfile.TemporaryDirectory() as directory:
                name = recovery.capture(engine, directory, manual)
                if not name:
                    return None
                target = Path(directory) / name
                if target.stat().st_size > MAX_BYTES:
                    raise Conflict("Snapshot exceeds the 50 MB cloud limit.")
                # Publish the checksum last. The list ignores incomplete pairs.
                prefix = self.prefix(engine)
                for path in (target, target.with_suffix(".sha256")):
                    remote = prefix + path.name
                    payload = path.read_bytes()
                    self.blobs.put_blob(remote, payload, access="private", add_random_suffix=False)
                    if self.blobs.get_blob(remote, access="private").body != payload:
                        raise OSError("Backup read-back failed.")
            if not manual:
                daily = [f["name"] for f in files if f["name"].startswith("daily-")]
                for old in daily[DAILY - 1:]:
                    self.blobs.delete_blob([prefix + old, prefix + old[:-4] + ".sha256"])
            return name


def operation(action, *args):
    """Do not log credentials, provider error payloads or customer filenames."""
    try:
        return action(*args)
    except Conflict:
        raise
    except Exception as exc:
        logging.getLogger("uvicorn.error").error("Private backup failed (%s)", type(exc).__name__)
        raise OSError("Private storage unavailable.") from None
