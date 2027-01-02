"""Deployment settings. Hosted mode is explicit and cannot fall back to local data."""

import os
import re
import secrets
from dataclasses import dataclass, field

import certifi
from fastapi import HTTPException, Request
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
TOKEN = re.compile(r"[A-Za-z0-9_-]{32,80}")


def postgres_url(raw):
    try:
        url = make_url(raw)
        valid = (
            url.drivername in {"postgres", "postgresql", "postgresql+psycopg"}
            and url.username and url.password and url.database and url.host
            and url.query.get("sslmode", "verify-full") in {"require", "verify-full"}
            and url.query.get("channel_binding", "prefer") in {"require", "prefer"}
            and not set(url.query).difference({"sslmode", "channel_binding", "connect_timeout"})
        )
        if valid:
            return url.set(drivername="postgresql+psycopg").update_query_dict({
                "sslmode": "verify-full", "sslrootcert": certifi.where(), "connect_timeout": "10"
            })
    except (ArgumentError, ValueError, TypeError):
        # Never propagate a driver parser error containing the supplied URL.
        pass
    raise RuntimeError("Configure a TLS PostgreSQL DATABASE_URL with credentials.")


@dataclass(frozen=True)
class Hosted:
    host: str
    database: URL = field(repr=False)
    setup: str = field(repr=False)
    cron: str = field(repr=False)
    storage: bool

    @classmethod
    def read(cls, env=None):
        env = os.environ if env is None else env
        host = env.get("ENTERPRISEOS_HOST") or env.get("VERCEL_PROJECT_PRODUCTION_URL", "")
        if not HOST.fullmatch(host) or len(host) > 253:
            raise RuntimeError("Set ENTERPRISEOS_HOST to one lowercase DNS hostname.")
        if env.get("ENTERPRISEOS_DEMO", "0") != "0":
            raise RuntimeError("Hosted mode cannot seed demo data.")
        setup = env.get("ENTERPRISEOS_SETUP_KEY", "")
        cron = env.get("CRON_SECRET", "")
        if not TOKEN.fullmatch(setup) or not TOKEN.fullmatch(cron) or setup == cron:
            raise RuntimeError("Set separate random setup and cron secrets (32–80 URL-safe characters).")
        return cls(host, postgres_url(env.get("DATABASE_URL", "")), setup, cron,
                   bool(env.get("BLOB_READ_WRITE_TOKEN") or env.get("BLOB_STORE_ID")))

    def install(self, api):
        from .archive import Archive, operation

        api.state.archive = Archive() if self.storage else None

        @api.get("/api/cron/backup", include_in_schema=False)
        def daily(request: Request):
            auth = request.headers.get("authorization", "").encode()
            if not secrets.compare_digest(auth, ("Bearer " + self.cron).encode()):
                raise HTTPException(401, "Scheduler authentication required.")
            if not api.state.archive:
                raise HTTPException(503, "Private backup storage unavailable.")
            try:
                name = operation(api.state.archive.save, api.state.db)
            except OSError:
                raise HTTPException(503, "Private backup failed.") from None
            return {"status": "saved" if name else "skipped"}


def application():
    from .app import make_app

    # Never attach production credentials to preview builds.
    if os.getenv("VERCEL_ENV", "production") != "production":
        raise RuntimeError("Use an isolated production project for a hosted workspace.")
    return make_app(hosted=Hosted.read())
