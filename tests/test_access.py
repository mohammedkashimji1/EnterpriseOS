import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import make_app
from backend.db import MIGRATIONS, engine_for, transaction
from tests.test_api import KEY, OWNER, ApiCase


class AccessTests(ApiCase):
    def test_offline_docs_and_cache_policy(self):
        docs = self.api.get("/api/docs")
        self.assertEqual(docs.status_code, 200)
        self.assertIn("POST  /api/auth/register", docs.text)
        self.assertNotIn("<script", docs.text)
        self.assertIn("connect-src 'self'", docs.headers["content-security-policy"])
        self.assertEqual(
            self.api.get("/api/workspace").headers["cache-control"], "no-store"
        )

    def client(self):
        return self.enterContext(
            TestClient(make_app(self.url, demo=True, setup_key=KEY))
        )

    def member(self, role):
        account = dict(login=role, password="demo-password-2026")
        code = self.post(
            "/api/team", dict(login=role, name="Demo employee", role=role)
        )["code"]
        other = self.client()
        payload = dict(**account, code=code)
        self.assertEqual(
            other.post("/api/auth/activate", json=payload).status_code, 200
        )
        self.assertEqual(
            other.post("/api/auth/activate", json=payload).status_code, 403
        )
        return other

    def test_only_owner_can_inspect_setup_and_verify_backups(self):
        for role in ("admin", "accountant", "warehouse", "factory", "engineer", "sales"):
            with self.subTest(role=role):
                client = self.member(role)
                self.assertEqual(client.get("/api/company-check").status_code, 403)
                self.assertEqual(client.get("/api/backups").status_code, 403)
                self.assertEqual(client.post("/api/backups/verify", json={
                    "company": "home", "name": "example.eos"
                }).status_code, 403)
        check = self.api.get("/api/company-check").json()
        self.assertEqual(check["team"], dict(activated=6, pending=0, expired=0))
        self.assertNotIn("login", str(check))
        self.post("/api/auth/logout", {}, 200)
        self.assertEqual(self.api.get("/api/company-check").status_code, 401)
        self.assertEqual(self.api.post("/api/backups/verify", json={
            "name": "example.eos", "company": "home"
        }).status_code, 401)

    def test_setup_is_scoped_and_training_label_survives_rename(self):
        self.post("/api/companies", dict(name="Practice", examples=True))
        workspace = self.api.get("/api/workspace").json()
        org = workspace["user"]["org"]
        self.assertTrue(workspace["user"]["training"])
        self.post("/api/companies/rename", dict(name="New label"), 200)
        self.assertTrue(self.api.get("/api/auth/session").json()["user"]["training"])
        self.post("/api/team", dict(login="learner", name="Learner", role="sales"))
        report = self.api.get("/api/company-check").json()
        self.assertEqual(report["products"], len(workspace["products"]))
        self.assertGreater(report["products"], 0)
        self.assertEqual(report["team"], dict(activated=0, pending=1, expired=0))
        self.post("/api/companies", dict(name="New company"))
        self.assertEqual(self.api.get("/api/company-check", headers={
            "X-Workspace": OWNER["login"] + ":" + org
        }).status_code, 409)
        real = self.api.get("/api/company-check").json()
        self.assertEqual(real["products"], 0)
        self.assertFalse(real["seller"])
        self.assertEqual(real["team"], dict(activated=0, pending=0, expired=0))
        current = self.api.get("/api/auth/session").json()["user"]
        self.assertFalse(current["training"])
        self.assertEqual([c["name"] for c in current["companies"] if c["training"]], ["New label"])

    def test_access_review_is_current_and_restricted(self):
        from backend.access import ACCESS
        review = self.api.get("/api/access-review").json()
        self.assertEqual(review, {k: sorted(v) for k, v in ACCESS.items()})
        self.assertEqual(review["sales"], ["sell"])
        self.assertNotIn("manage", review["factory"])
        self.assertNotIn("backup", review["admin"])
        self.assertEqual(self.client().get("/api/access-review").status_code, 401)
        self.assertEqual(self.member("sales").get("/api/access-review").status_code, 403)

    def test_end_employee_sessions_without_disabling_access(self):
        employee = self.member("sales")
        manager = self.member("admin")
        second = self.client()
        body = dict(login="sales", password="demo-password-2026")
        self.assertEqual(second.post("/api/auth/login", json=body).status_code, 200)

        def count():
            return next(m["sessions"] for m in manager.get("/api/team").json() if m["login"] == "sales")

        self.assertEqual(count(), 2)
        path = "/api/team/sales/sign-out"
        self.assertEqual(employee.post(path, json={}).status_code, 403)
        for login in ["admin", "demo.owner"]:
            self.assertEqual(manager.post("/api/team/" + login + "/sign-out", json={}).status_code, 403)
        self.assertEqual(manager.post(path, json={}).json()["removed"], 2)
        self.assertEqual(count(), 0)
        for client in [employee, second]:
            self.assertEqual(client.get("/api/workspace").status_code, 401)
        self.assertEqual(employee.post("/api/auth/login", json=body).status_code, 200)
        self.assertEqual(count(), 1)
        self.assertIn("Employee signed out", manager.get("/api/activity").text)
        self.post("/api/companies", dict(name="Separate workspace"))
        self.post(path, {}, 404)
        self.assertEqual(employee.get("/api/workspace").status_code, 200)

    def test_stale_access_form_cannot_override_another_change(self):
        self.member("engineer")
        path = "/api/team/engineer"
        doc = dict(active=True, role="factory", expected_active=True, expected_role="engineer")
        self.post(path, doc, 200)
        self.post(path, dict(doc, role="sales"), 409)
        self.post(path, dict(doc, expected_role="factory", active=False), 200)
        self.post(path, dict(doc, expected_role="factory", role="sales"), 409)
        staff = self.api.get("/api/team").json()
        member = next(m for m in staff if m["login"] == "engineer")
        self.assertEqual((member["role"], member["active"]), ("factory", 0))

    def test_first_owner_and_logout(self):
        other = self.client()
        for path in ("workspace", "orders/PO-1041", "ledger", "team", "activity"):
            self.assertEqual(other.get("/api/" + path).status_code, 401)
        self.assertEqual(
            other.post(
                "/api/auth/register",
                json=dict(**OWNER, name="Other", company="Other", code=KEY),
            ).status_code,
            409,
        )
        self.assertEqual(
            other.post(
                "/api/auth/login", json=dict(OWNER, password="incorrectly-typed")
            ).status_code,
            401,
        )
        other.cookies.update(self.api.cookies)
        self.post("/api/auth/logout", {}, 200)
        self.assertEqual(other.get("/api/workspace").status_code, 401)
        self.assertNotIn("password_hash", self.api.get("/api/auth/session").text)

    def test_isolated_companies_reuse_identifiers(self):
        self.post("/api/companies", dict(name="New factory"))
        w = self.api.get("/api/workspace").json()
        self.assertEqual((w["orders"], w["stock"], w["designs"]), ([], [], []))
        self.assertEqual(self.api.get(self.po).status_code, 404)
        self.receive(code=404)
        self.assertEqual(
            self.api.post(
                "/api/orders", json={}, headers={"X-Workspace": "demo.owner:home"}
            ).status_code,
            422,
        )
        payload = dict(
            id="PO-1041",
            supplier="New vendor",
            due="2027-05-01",
            lines=[dict(sku="WHL-05", name="Unrelated part", units=1, price=500)],
        )
        self.assertEqual(
            self.api.post(
                "/api/orders", json=payload, headers={"X-Workspace": "demo.owner:home"}
            ).status_code,
            409,
        )
        self.post("/api/orders", payload)
        self.receive("GRN-1041", units=1)
        self.post(
            self.po + "/invoices",
            dict(id="INV-1041", lines=[dict(sku="WHL-05", units=1, price=500)]),
        )
        self.post(self.po + "/review", {}, 200)
        self.post(self.po + "/post", {})
        self.assertEqual(self.api.get("/api/ledger").json()["net"], 500)
        self.post("/api/companies/switch", dict(id="home"), 200)
        self.assertEqual(self.api.get("/api/ledger").json()["entries"], [])
        self.assertEqual(self.api.get(self.po).json()["status"], "On hold")
        self.assertEqual(self.capacity(), 190)
        self.assertNotIn("New vendor", self.api.get("/api/workspace").text)
        self.assertNotIn("Journal posted", self.api.get("/api/activity").text)

    def test_warehouse_access_and_revocation(self):
        other = self.member("warehouse")
        self.assertEqual(other.get("/api/ledger").status_code, 403)
        self.assertEqual(other.get("/api/team").status_code, 403)
        self.assertEqual(other.post(self.po + "/review", json={}).status_code, 403)
        self.assertEqual(
            other.post("/api/companies", json=dict(name="Other")).status_code, 403
        )
        payload = dict(id="R", lines=[dict(sku="WHL-05", units=50)])
        r = other.post(self.po + "/receipts", json=payload)
        self.assertEqual(r.status_code, 201)
        for obj in (other.get("/api/workspace"), other.get(self.po), r):
            for key in ("price", "billed_value", "invoice", "variance", "bill_price"):
                self.assertNotIn('"' + key + '":', obj.text)
        self.assertEqual(self.api.get(self.po).json()["status"], "Ready")
        self.post("/api/team/warehouse", dict(active=False, role="warehouse"), 200)
        self.assertEqual(other.get("/api/workspace").status_code, 401)
        self.assertEqual(
            other.post(
                "/api/auth/login",
                json=dict(login="warehouse", password="demo-password-2026"),
            ).status_code,
            401,
        )

    def test_engineer_and_finance(self):
        engineer = self.member("engineer")
        finance = self.member("accountant")
        self.assertEqual(engineer.get("/api/workspace").json()["orders"], [])
        self.assertEqual(engineer.get(self.po).status_code, 403)
        self.assertEqual(engineer.get("/api/ledger").status_code, 403)
        params = dict(model="Aero task chair", revision="A", quantity=100)
        plan = engineer.get("/api/plan", params=params)
        self.assertEqual(plan.status_code, 200)
        self.assertNotIn('"price"', plan.text)
        self.assertEqual(finance.get("/api/plan", params=params).status_code, 403)
        design = dict(
            id="B", model="Aero task chair", lines=[dict(sku="WHL-05", units=4)]
        )
        self.assertEqual(engineer.post("/api/designs", json=design).status_code, 201)
        self.assertEqual(finance.post("/api/designs", json=design).status_code, 403)
        self.assertEqual(
            finance.post("/api/orders/PO-1040/review", json={}).status_code, 200
        )
        self.assertEqual(
            finance.post("/api/orders/PO-1040/post", json={}).status_code, 201
        )

    def test_employee_cannot_switch_to_another_company(self):
        user = self.member("admin")
        self.post("/api/companies", dict(name="Second company"))
        org = self.api.get("/api/auth/session").json()["user"]["org"]
        self.assertEqual(
            user.post("/api/companies/switch", json=dict(id=org)).status_code, 403
        )
        self.assertEqual(
            user.post(
                "/api/team/demo.owner", json=dict(role="engineer", active=False)
            ).status_code,
            403,
        )
        self.assertEqual(
            user.post(
                "/api/team", json=dict(login="new.admin", name="Other", role="admin")
            ).status_code,
            403,
        )
        self.assertNotIn("Second company", user.get("/api/workspace").text)

    def test_renew_and_change_password(self):
        spec = dict(login="trainee", name="An employee", role="engineer")
        code = self.post("/api/team", spec)["code"]
        new = self.post("/api/team/trainee/renew", {}, 200)["code"]
        other = self.client()
        doc = dict(login="trainee", password="test-trainee-xyz", code=code)
        self.assertEqual(other.post("/api/auth/activate", json=doc).status_code, 403)
        self.assertEqual(
            other.post(
                "/api/auth/activate", json=dict(**{**doc, "code": new})
            ).status_code,
            200,
        )
        self.assertNotIn(code, self.api.get("/api/activity").text)
        self.post("/api/team/trainee", dict(active=True, role="accountant"), 200)
        self.assertEqual(other.get("/api/workspace").status_code, 401)
        self.post(
            "/api/auth/password",
            dict(old=OWNER["password"], password="new-test-phrase-2027"),
            200,
        )
        self.assertEqual(other.post("/api/auth/login", json=OWNER).status_code, 401)
        self.assertEqual(
            other.post(
                "/api/auth/login", json=dict(OWNER, password="new-test-phrase-2027")
            ).status_code,
            200,
        )

    def test_balanced_post_and_reversal(self):
        self.post(self.po + "/post", {}, 409)
        path = "/api/orders/PO-1040"
        self.post(path + "/post", {}, 409)
        self.post(path + "/review", {}, 200)
        self.assertEqual(self.api.get("/api/ledger").json()["net"], 0)
        self.post(path + "/post", {})
        self.post(path + "/post", {}, 409)
        j = self.api.get("/api/ledger").json()
        self.assertEqual(j["net"], 25000000)
        self.post(path + "/reverse", {"reason": " "}, 422)
        self.post(path + "/reverse", {"reason": "Incorrect period"})
        self.post(path + "/reverse", {"reason": "Repeat"}, 409)
        self.post(path + "/post", {}, 409)
        ledger = self.api.get("/api/ledger").json()
        self.assertEqual(ledger["net"], 0)
        reversal, post = ledger["entries"]
        self.assertEqual(
            (post["debit"], post["credit"], post["amount"]),
            (reversal["credit"], reversal["debit"], reversal["amount"]),
        )
        self.assertIn("Journal reversed", self.api.get("/api/activity").text)


class MigrationTest(unittest.TestCase):
    def test_existing_orders_preserved_and_bootstrap_protected(self):
        with tempfile.TemporaryDirectory() as folder:
            url = "sqlite:///" + (Path(folder) / "original.db").as_posix()
            db = engine_for(url)
            with transaction(db, write=True) as c:
                c.exec_driver_sql(
                    "CREATE TABLE migrations(version INTEGER PRIMARY KEY)"
                )
                for stmt in MIGRATIONS[0]:
                    c.exec_driver_sql(stmt)
                c.exec_driver_sql("INSERT INTO migrations VALUES(1)")
                c.exec_driver_sql("INSERT INTO suppliers VALUES('Widgets')")
                c.exec_driver_sql("INSERT INTO products VALUES('A','Widget')")
                c.exec_driver_sql(
                    "INSERT INTO orders VALUES('PO-77','Widgets','2027-01-01','2026-12-01')"
                )
                c.exec_driver_sql("INSERT INTO order_lines VALUES('PO-77','A',5,1000)")
            db.dispose()
            with TestClient(make_app(url, demo=True, setup_key=KEY)) as api:
                doc = dict(**OWNER, name="Owner", company="Aero", code="wrong")
                self.assertEqual(
                    api.post("/api/auth/register", json=doc).status_code, 403
                )
                self.assertEqual(api.get("/api/workspace").status_code, 401)
                doc["code"] = KEY
                self.assertEqual(
                    api.post("/api/auth/register", json=doc).status_code, 201
                )
                self.assertEqual(
                    api.get("/api/orders/PO-77").json()["ordered_value"], 5000
                )
                self.assertEqual(len(api.get("/api/workspace").json()["orders"]), 1)
