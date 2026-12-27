import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import patch

from backend import access, db, recovery
from tests.test_api import OWNER, ApiCase


class OwnerProtection(ApiCase):
    def code(self):
        return self.post("/api/auth/owner-code", {"password": OWNER["password"]}, 200)[
            "code"
        ]

    def test_rotated_code_one_use_and_revoked_sessions(self):
        self.post("/api/auth/backup-key", {"password": "incorrect password"}, 400)
        old = self.code()
        latest = self.code()
        credentials = {
            "login": OWNER["login"],
            "password": "changed password after reset",
        }
        endpoint = "/api/auth/recover-owner"
        self.post(endpoint, dict(credentials, code=old), 400)
        self.post(endpoint, dict(credentials, code=latest), 200)
        self.assertEqual(self.api.get("/api/workspace").status_code, 401)
        self.post(endpoint, dict(credentials, code=latest), 400)
        self.post("/api/auth/login", OWNER, 401)
        self.post("/api/auth/login", credentials, 200)

    def test_expiry_and_password_change(self):
        doc = dict(OWNER, code=self.code())
        with patch.object(access, "clock", return_value=access.clock() + 91 * 86400):
            self.post("/api/auth/recover-owner", doc, 400)
        self.post(
            "/api/auth/password",
            dict(old=OWNER["password"], password="other new passphrase"),
            200,
        )
        self.post("/api/auth/recover-owner", doc, 400)

    def test_v06_restore_migrates_only_the_recovery_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "backups"
            folder.mkdir()
            legacy = folder / "manual-20261201-110000-12345678.sqlite"
            engine = db.engine_for("sqlite:///" + legacy.as_posix())
            try:
                with patch.object(db, "MIGRATIONS", db.MIGRATIONS[:6]):
                    db.migrate(engine)
                with db.transaction(engine, write=True) as c:
                    c.exec_driver_sql(
                        "INSERT INTO users(login,name) VALUES ('example','Owner')"
                    )
                    c.exec_driver_sql(
                        "INSERT INTO membership VALUES ('home','example','owner',1)"
                    )
                    c.exec_driver_sql("""INSERT INTO org_payroll VALUES('home','example','2026-10',
                        '2026-11-01',50000,2,0,100,50000,49900,0,'example',NULL)""")
            finally:
                engine.dispose()
            original = recovery.digest(legacy)
            legacy.with_suffix(".sha256").write_text(original, encoding="ascii")
            copy = recovery.recover(folder, legacy.name)
            engine = db.engine_for("sqlite:///" + copy.as_posix())
            try:
                db.migrate(engine)
                with db.transaction(engine, write=True) as c:
                    recovery.initialize_key(c)
                    record = c.exec_driver_sql(
                        "SELECT net,deduction_rate,rate_amount FROM org_payroll"
                    ).one()
                    self.assertEqual(tuple(record), (49900, 0, 0))
                self.assertTrue(recovery.capture(engine, folder).endswith(".eos"))
                self.assertEqual(original, recovery.digest(legacy))
            finally:
                engine.dispose()

    def test_setup_and_verification_without_restoring_or_exposing_secrets(self):
        api = self.api
        status = "/api/company-check"
        check = "/api/backups/verify"
        self.assertIsNone(api.get(status).json()["recovery_expires"])
        self.assertFalse(api.get(status).json()["backup_enabled"])
        self.post(check, dict(company="home", name="missing.eos"), 409)
        secret = self.code()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "snapshots"
            api.app.state.backup_folder = folder
            self.assertIsNone(api.get(status).json()["backup_day"])
            name = self.post("/api/backups", {})["name"]
            doc = dict(name=name, company="home")
            setup = api.get(status).json()
            self.assertGreater(setup["recovery_expires"], access.clock())
            self.assertEqual(setup["backup_day"], name.split("-")[1])
            self.assertNotIn(secret, str(setup))
            self.post(check, dict(doc, company="other"), 409)
            self.post(check, dict(doc, name="../" + name), 409)
            before = api.get("/api/workspace").json()
            result = self.post(check, doc, 200)
            self.assertEqual(result, dict(name=name, schema=len(db.MIGRATIONS),
                                          includes_company=True, products=len(before["products"])))
            self.assertEqual(before["orders"], api.get("/api/workspace").json()["orders"])
            self.assertFalse((folder.parent / "recovered").exists())
            self.assertEqual(len(list(folder.iterdir())), 2)
            self.post("/api/companies", dict(name="Created after snapshot"))
            org = api.get("/api/workspace").json()["user"]["org"]
            result = self.post(check, dict(doc, company=org), 200)
            self.assertFalse(result["includes_company"])
            self.assertIsNone(result["products"])
            self.assertEqual(api.get(status).json()["products"], 0)

    def test_incomplete_or_unreadable_snapshot_is_not_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.api.app.state.backup_folder = folder
            name = self.post("/api/backups", {})["name"]
            doc = dict(company="home", name=name)
            target = folder / name
            check = "/api/backups/verify"
            target.write_bytes(b"incomplete test copy")
            self.post(check, doc, 409)
            target.with_suffix(".sha256").unlink()
            self.post(check, doc, 409)
            self.assertIsNone(self.api.get("/api/company-check").json()["backup_day"])
            self.assertEqual(self.api.get("/api/backups").json()["files"], [])

    def test_no_live_secrets_in_restore(self):
        self.code()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "backups"
            name = recovery.capture(self.api.app.state.db, folder)
            key = self.post(
                "/api/auth/backup-key", {"password": OWNER["password"]}, 200
            )["code"]
            path = recovery.recover(folder, name, key)
            conn = sqlite3.connect(path)
            try:
                for table in ("sessions", "owner_recovery", "backup_key"):
                    self.assertEqual(
                        conn.execute("SELECT count(*) FROM " + table).fetchone()[0], 0
                    )
            finally:
                conn.close()
