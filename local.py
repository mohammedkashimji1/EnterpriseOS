"""Start the development workspace. Handles an optional isolated Windows PostgreSQL cluster."""

import argparse
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.request import urlopen

from backend.version import VERSION
from backend.dashboard import ready

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / ".runtime"
BIN = RUNTIME / "node_modules/@embedded-postgres/windows-x64/native/bin"
DATA = RUNTIME / "postgres"
SECRET = RUNTIME / "local.pass"
PORT = 55438


def postgres(stop=False):
    import psycopg
    from psycopg import sql

    ctl = [BIN / "pg_ctl.exe", "-D", DATA]
    if stop:
        subprocess.run(ctl + ["-m", "fast", "-w", "stop"], check=True)
        return
    if not (DATA / "PG_VERSION").exists():
        if not SECRET.exists():
            SECRET.write_text(secrets.token_hex(24) + "\n", encoding="ascii")
        subprocess.run(
            [
                BIN / "initdb.exe",
                "-D",
                DATA,
                "--username=eos_admin",
                "--auth=scram-sha-256",
                "--pwfile=" + str(SECRET),
                "--locale=C",
                "--encoding=UTF8",
            ],
            check=True,
        )
    password = SECRET.read_text(encoding="ascii").strip()
    with socket.socket() as probe:
        probe.settimeout(2)
        running = probe.connect_ex(("127.0.0.1", PORT)) == 0
    if not running:
        subprocess.run(
            ctl
            + [
                "-l",
                RUNTIME / "postgres.log",
                "-o",
                f"-h 127.0.0.1 -p {PORT}",
                "-w",
                "start",
            ],
            check=True,
        )
    with psycopg.connect(
        host="127.0.0.1",
        port=PORT,
        user="eos_admin",
        password=password,
        dbname="postgres",
        autocommit=True,
    ) as db:
        if (
            Path(db.execute("SHOW data_directory").fetchone()[0]).resolve()
            != DATA.resolve()
        ):
            raise RuntimeError("Unexpected PostgreSQL cluster on EnterpriseOS port.")
        key = RUNTIME / "app.pass"
        if not key.exists():
            key.write_text(secrets.token_hex(24), encoding="ascii")
        app_pass = key.read_text(encoding="ascii").strip()
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='eos_app'").fetchone():
            db.execute(
                sql.SQL("CREATE ROLE eos_app LOGIN PASSWORD {}").format(
                    sql.Literal(app_pass)
                )
            )
        if not db.execute(
            "SELECT 1 FROM pg_database WHERE datname='enterpriseos'"
        ).fetchone():
            db.execute("CREATE DATABASE enterpriseos OWNER eos_app")
    return f"postgresql+psycopg://eos_app:{app_pass}@127.0.0.1:{PORT}/enterpriseos"


def open_when_ready(port, attempts):
    base = f"http://127.0.0.1:{port}"
    for _ in range(attempts):
        try:
            with urlopen(base + "/openapi.json", timeout=1) as r:
                import json

                info = json.load(r)["info"]
                if info["title"] == "EnterpriseOS":
                    if info.get("version") != VERSION:
                        raise SystemExit(
                            "An older EnterpriseOS server is open. Stop it with Ctrl+C in its terminal, then run this launcher again."
                        )
                    with urlopen(base + "/api/ready", timeout=2) as health:
                        if json.load(health).get("status") != "ok":
                            return False
                    # Only the local launcher can prefill the initial owner key.
                    # Never attach the key to an HTTP request.
                    key = RUNTIME / "owner-setup.txt"
                    fragment = ""
                    if port == 8421 and key.is_file():
                        with urlopen(base + "/api/auth/session", timeout=2) as check:
                            state = json.load(check)
                            value = key.read_text(encoding="ascii").strip()
                            import hashlib

                            if (
                                state.get("setup")
                                and state.get("challenge")
                                == hashlib.sha256(value.encode()).hexdigest()
                            ):
                                fragment = "#setup=" + value
                    webbrowser.open(base + fragment)
                    return True
        except (OSError, ValueError, KeyError):
            pass
        if attempts > 1:
            time.sleep(0.4)
    return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["serve", "test", "stop-db"], default="serve", nargs="?"
    )
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--sqlite", action="store_true")
    parser.add_argument("--port", type=int, default=8421)
    args = parser.parse_args()
    os.chdir(ROOT)
    if args.action == "stop-db":
        postgres(stop=True)
        sys.exit()
    if args.action == "serve" and not ready():
        sys.exit("Install the matching dashboard or start with Start-EnterpriseOS.cmd.")
    if args.open and args.action == "serve" and open_when_ready(args.port, 1):
        sys.exit()
    if args.sqlite:
        os.environ.pop("ENTERPRISEOS_DB", None)
        os.environ.pop("ENTERPRISEOS_TEST_POSTGRES", None)
    elif (BIN / "postgres.exe").exists() and "ENTERPRISEOS_DB" not in os.environ:
        url = postgres()
        os.environ["ENTERPRISEOS_DB"] = url
        os.environ["ENTERPRISEOS_TEST_POSTGRES"] = url
    if args.action == "test":
        sys.exit(subprocess.call([sys.executable, "-m", "unittest", "-v"]))
    if args.open:
        threading.Thread(
            target=open_when_ready, args=(args.port, 75), daemon=True
        ).start()
    import uvicorn

    uvicorn.run("backend.app:app", host="127.0.0.1", port=args.port)
