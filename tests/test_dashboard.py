import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from backend import dashboard
from backend.version import VERSION
from tests.test_api import ApiCase


class DashboardPackage(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.output = self.root / "web" / "out"
        self.output.mkdir(parents=True)
        (self.output / "index.html").write_text("previous")
        self.files = {
            "dashboard-version.txt": VERSION,
            "index.html": '<title>EnterpriseOS</title><script src="/_next/static/app.js"></script>'
                          '<link rel="stylesheet" href="/_next/static/app.css">',
            "_next/static/app.js": "/* script */",
            "_next/static/app.css": "/* style */",
            "enterpriseos-products.csv": "sku,name",
            "enterpriseos-delivery-history.csv": "order_id,supplier",
        }

    def install(self, expected=None):
        archive = self.root / "app.zip"
        with ZipFile(archive, "w") as bundle:
            for path, value in self.files.items():
                bundle.writestr(path, value)
        dashboard.install(archive, expected or hashlib.sha256(archive.read_bytes()).hexdigest(), self.root)

    def test_valid_bundle_keeps_previous_dashboard(self):
        self.assertFalse(dashboard.ready(self.output))
        self.install()
        self.assertTrue(dashboard.ready(self.output))
        saved = list((self.root / ".runtime" / "dashboards").glob("*/index.html"))
        self.assertEqual([p.read_text() for p in saved], ["previous"])

    def test_bad_archive_never_replaces_current_dashboard(self):
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.install("0" * 64)
        for name, value in (("../file", "bad"), ("backend.py", "bad"),
                            ("dashboard-version.txt", "0.1"), ("_next/static/app.js", "")):
            with self.subTest(file=name), patch.dict(self.files, {name: value}), self.assertRaises(ValueError):
                self.install()
        self.assertEqual((self.output / "index.html").read_text(), "previous")


class Readiness(ApiCase):
    def test_live_database_is_not_enough_for_readiness(self):
        with patch.object(dashboard, "ready", return_value=False):
            self.assertEqual(self.api.get("/api/health").status_code, 200)
            self.assertEqual(self.api.get("/api/ready").status_code, 503)
        with patch.object(dashboard, "ready", return_value=True):
            self.assertEqual(self.api.get("/api/ready").json()["version"], VERSION)
