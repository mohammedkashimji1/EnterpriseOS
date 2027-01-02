"""Build the Windows distribution from a clean CI checkout."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from backend import dashboard


def main():
    if not os.environ.get("CI"):
        raise RuntimeError("Run packaging only in a clean CI checkout.")
    target = Path("dist/EnterpriseOS").resolve()
    (target / "web").mkdir(parents=True)
    (target / "backend").mkdir()
    for src in Path("backend").glob("*.py"):
        shutil.copyfile(src, target / "backend" / src.name)
    for name in (
        "local.py", "Start-EnterpriseOS.cmd", "purchasing.py", "README.md",
        "requirements.txt", "requirements-postgres.txt", "EnterpriseOS-Preview.html",
    ):
        shutil.copyfile(name, target / name)
    for relative in (
        "docs/guide.md", "docs/hosting.md", "docs/lesson-01.md", "docs/index.html",
        "docs/samples/Furniture.csv", "docs/samples/LED-Lighting.csv",
        "web/public/enterpriseos-products.csv", "web/public/enterpriseos-delivery-history.csv",
    ):
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(relative, destination)
    with TemporaryDirectory() as tmp:
        archive = Path(tmp) / "web.zip"
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as z:
            for src in dashboard.OUTPUT.rglob("*"):
                if src.is_file():
                    z.write(src, src.relative_to(dashboard.OUTPUT))
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        subprocess.run(
            [sys.executable, "-B", "-m", "backend.dashboard", "--archive", str(archive), "--sha256", digest],
            cwd=target, check=True,
        )
        smoke = """
import sys
from pathlib import Path
from fastapi.testclient import TestClient
from backend.app import make_app
from backend.dashboard import ROOT
from backend.version import VERSION
assert ROOT == Path.cwd()
with TestClient(make_app("sqlite:///" + sys.argv[1], setup_key="temporary-ci-code-only")) as client:
    assert client.get("/api/ready").json()["version"] == VERSION
    assert "EnterpriseOS" in client.get("/").text
    assert client.get("/api/auth/session").json()["setup"]
    assert client.get("/api/workspace").status_code == 401
"""
        subprocess.run(
            [sys.executable, "-B", "-c", smoke, (Path(tmp) / "ci.sqlite").as_posix()],
            cwd=target, check=True,
        )
    assert not (target / "data").exists()
    assert not any(p.is_file() for p in (target / ".runtime").rglob("*"))
    print("Installed and verified the prebuilt Windows package with a disposable database")


if __name__ == "__main__":
    main()
