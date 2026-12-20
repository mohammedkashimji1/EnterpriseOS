"""Verify and install the private CI dashboard without running a local build."""

import argparse
import hashlib
from html.parser import HTMLParser
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from .version import VERSION

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "web" / "out"


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = set()

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "script" or (tag == "link" and fields.get("rel") == "stylesheet"):
            path = fields.get("src" if tag == "script" else "href")
            if path:
                self.paths.add(path.split("?")[0])


def ready(directory=OUTPUT):
    try:
        marker = directory / "dashboard-version.txt"
        if marker.read_text(encoding="utf-8").strip() != VERSION:
            return False
        html = (directory / "index.html").read_text(encoding="utf-8")
        assets = Assets()
        assets.feed(html)
        return (
            "EnterpriseOS" in html
            and any(name.endswith(".js") for name in assets.paths)
            and any(name.endswith(".css") for name in assets.paths)
            and all(
                name.startswith("/_next/static/") and ".." not in name and "\\" not in name
                and (directory / name[1:]).is_file() and (directory / name[1:]).stat().st_size
                for name in assets.paths
            )
            and all((directory / name).is_file() for name in (
                "enterpriseos-products.csv", "enterpriseos-delivery-history.csv"
            ))
        )
    except (OSError, UnicodeError, ValueError):
        return False


def install(archive, expected, root=ROOT):
    """Stage on the same volume and preserve any previous build."""
    root = root.resolve()
    web = root / "web"
    out = web / "out"
    previous = root / ".runtime" / "dashboards"
    if any(p.resolve() != p for p in (web, out, previous)):
        raise ValueError("Use ordinary project directories for installation.")
    if not re.fullmatch(r"[a-fA-F0-9]{64}", expected):
        raise ValueError("Use the complete SHA-256 digest from the successful workflow.")
    with archive.open("rb") as stream, TemporaryDirectory(dir=web) as temp:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(65536), b""):
            digest.update(block)
        if digest.hexdigest() != expected.lower():
            raise ValueError("Dashboard checksum mismatch.")
        stage = Path(temp) / "out"
        stage.mkdir()
        with ZipFile(stream) as bundle:
            entries = bundle.infolist()
            if len(entries) > 5000 or sum(e.file_size for e in entries) > 100_000_000:
                raise ValueError("Unexpected dashboard size.")
            for entry in entries:
                parts = entry.filename.rstrip("/").split("/")
                if any(
                    not re.fullmatch(r"[A-Za-z0-9_.@~+-]+", part)
                    or part.startswith(".") or part.endswith(".")
                    or re.fullmatch(r"(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])", part.split(".")[0])
                    for part in parts
                ):
                    raise ValueError("Unexpected dashboard path.")
                if entry.is_dir():
                    continue
                target = stage.joinpath(*parts)
                if target.suffix not in {".js", ".css", ".html", ".csv", ".txt", ".json",
                                         ".woff2", ".svg", ".ico", ".png"}:
                    raise ValueError("Unexpected dashboard file.")
                target.parent.mkdir(exist_ok=True, parents=True)
                with bundle.open(entry) as source, target.open("xb") as dest:
                    shutil.copyfileobj(source, dest)
        if not ready(stage):
            raise ValueError(f"Dashboard files are incomplete or do not match v{VERSION}.")
        previous.mkdir(exist_ok=True, parents=True)
        saved = previous / uuid4().hex
        if out.exists():
            out.rename(saved)
        try:
            stage.rename(out)
        except OSError:
            if saved.exists():
                saved.rename(out)
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    if args.archive:
        try:
            install(args.archive, args.sha256 or "")
        except (ValueError, OSError, BadZipFile) as exc:
            parser.exit(1, f"Dashboard installation failed. {exc}\n")
    if not ready():
        parser.exit(1, f"Dashboard v{VERSION} needs installation or rebuilding.\n")
    print(f"EnterpriseOS dashboard v{VERSION} is ready.")
