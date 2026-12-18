import base64
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import catalog, db, office, recovery, service, suppliers
from backend.app import make_app
from tests.test_api import ApiCase, KEY, OWNER
from tests.test_catalog import ITEM
from tests.test_fulfilment import A, B, BACK, BASKET, ORDER, SEND, move
from tests.test_office import BUYER, MONTH, SELLER


class CatalogueImports(ApiCase):
    url_import = "/api/products/import"

    def products(self):
        return self.api.get("/api/workspace").json()["products"]

    def test_empty_company_csv_and_json_persist_and_stay_separate(self):
        self.post("/api/companies", dict(name="Real catalogue"))
        self.assertEqual(self.products(), [])
        csv = "Item code,Product name,Type,Stock,Selling price\nSKU1,Monitor,Finished goods,5,110.50"
        result = self.post(self.url_import, dict(content=csv, preview=True), 200)
        self.assertEqual(result["items"][0]["price"], 11050)
        self.assertEqual(self.products(), [])
        self.post(self.url_import, dict(content=csv, preview=False, destination="home"), 409)
        self.post(self.url_import, dict(content=csv, preview=False, destination=result["destination"]), 200)
        raw = dict(sku="RAW1", name="Copper", kind="Raw material", quantity=6, unit_cost=12.34)
        doc = dict(source="json", content=json.dumps({"products": [raw]}), preview=False)
        self.post(self.url_import, doc, 200)
        self.assertEqual({p["sku"] for p in self.products()}, {"SKU1", "RAW1"})
        with TestClient(make_app(self.url, setup_key=KEY)) as client:
            self.assertEqual(client.post("/api/auth/login", json=OWNER).status_code, 200)
            client.post("/api/companies/switch", json=dict(id=result["destination"]))
            workspace = client.get("/api/workspace").json()
            self.assertEqual(workspace["stock"][0]["value"], 7404)
            self.assertEqual(len(workspace["products"]), 2)
        self.post("/api/companies/switch", dict(id="home"), 200)
        self.assertFalse(any(p["sku"] == "SKU1" for p in self.products()))

    def test_bad_uploads_do_not_write_partial_data(self):
        good = dict(sku="NEW", name="Box", kind="Finished", price=24)
        original = self.products()
        for raw in [
            json.dumps([good, dict(good, sku="new")]),
            json.dumps([good, dict(good, sku="BAD", price=-1)]),
            json.dumps([dict(good, price_inr=2)]),
            '{"products":[{"sku":"Z","sku":"Y"}]}',
            json.dumps([dict(good, opening=True)]), "[", "null",
        ]:
            self.post(self.url_import, dict(content=raw, source="json", preview=False), 409)
        self.post(self.url_import, dict(content="not a database", source="sqlite", preview=False), 409)
        self.assertEqual(original, self.products())

    @unittest.skipUnless(hasattr(sqlite3.Connection, "deserialize"), "SQLite deserialization unavailable")
    def test_sqlite_database_with_unrelated_records_and_view_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.db"
            for view in (True, False):
                db = sqlite3.connect(path)
                try:
                    if view:
                        db.execute("CREATE TABLE other (memo TEXT)")
                        db.execute("INSERT INTO other VALUES ('private company information')")
                        db.execute("CREATE VIEW products AS SELECT memo AS sku FROM other")
                    else:
                        db.execute("DROP VIEW products")
                        db.execute("CREATE TABLE products(sku TEXT, name TEXT, type TEXT, price REAL, stock INTEGER)")
                        db.execute("INSERT INTO products VALUES ('DB1','Chair','Finished',99.50,3)")
                    db.commit()
                finally:
                    db.close()
                content = base64.b64encode(path.read_bytes()).decode("ascii")
                doc = dict(source="sqlite", content=content, preview=True)
                if view:
                    self.post(self.url_import, doc, 409)
                else:
                    preview = self.post(self.url_import, doc, 200)
                    self.assertEqual(preview["items"][0]["price"], 9950)
                    self.assertNotIn("private company", str(preview))
                    self.post(self.url_import, dict(doc, preview=False), 200)
                    self.assertEqual(next(p for p in self.products() if p["sku"] == "DB1")["available"], 3)

    def test_sales_staff_cannot_import(self):
        code = self.post("/api/team", dict(role="sales", login="sales.test", name="Seller"))["code"]
        with TestClient(make_app(self.url, setup_key=KEY)) as other:
            other.post("/api/auth/activate", json=dict(code=code, login="sales.test", password="testing-password"))
            for preview in (True, False):
                response = other.post(self.url_import, json=dict(source="json", content="[]", preview=preview))
                self.assertEqual(response.status_code, 403)


class DeliveryBilling(ApiCase):
    def setUp(self):
        super().setUp()
        self.post("/api/products", ITEM)
        self.post("/api/products", dict(ITEM, sku=B, name="Chair", price=10000, opening=5))
        for party in (SELLER, BUYER):
            self.post("/api/contacts", party, 200)
        self.post("/api/sales", ORDER)
        self.post(SEND, move("D1", 1, 1), 200)
        self.post(SEND, move("D2", 1, 2), 200)

    def bills(self):
        return {b["dispatch"]: b for b in self.api.get("/api/billing").json()}

    def quantity(self):
        items = self.api.get("/api/workspace").json()["products"]
        return next(i["available"] for i in items if i["sku"] == A)

    def test_only_one_billing_mode_and_one_invoice_per_dispatch(self):
        self.post("/api/billing", dict(BASKET, dispatch="MISSING"), 409)
        self.post("/api/billing", dict(BASKET, dispatch="D1"))
        self.post("/api/billing", dict(BASKET, dispatch="D1"), 409)
        self.post("/api/billing", BASKET, 409)
        self.post("/api/billing", dict(BASKET, dispatch="D2"))
        bills = self.bills()
        self.assertEqual((bills["D1"]["total"], bills["D2"]["total"]), (34100, 44600))
        self.post(BACK, move("R", 1, 0, "Missing source"), 409)
        self.post(BACK, dict(move("R", 0, 2, "Over"), dispatch="D1"), 409)
        self.post(BACK, dict(move("R", 1, 0, "Unopened"), dispatch="D1"))
        self.assertFalse(self.bills()["D2"]["pending"])
        self.assertEqual(self.bills()["D1"]["pending"][0]["total"], 23600)
        self.post(BACK, dict(move("R2", 1, 0, "Repeated"), dispatch="D1"), 409)
        wrong = "/api/billing/" + bills["D2"]["id"] + "/credits"
        self.post(wrong, dict(movement="R", expected_total=23600), 409)

    def test_concurrent_whole_and_delivery_bills(self):
        def send(doc):
            return self.api.post("/api/billing", json=doc).status_code
        with ThreadPoolExecutor(2) as pool:
            statuses = list(pool.map(send, [BASKET, dict(BASKET, dispatch="D1")]))
        self.assertEqual(sorted(statuses), [201, 409])
        self.assertEqual(len(self.bills()), 1)

    def test_inspection_holds_stock_and_keeps_damage_cost(self):
        bid = self.post("/api/billing", BASKET)["id"]
        self.post("/api/billing", dict(BASKET, dispatch="D2"), 409)
        self.post(BACK, dict(move("R1", 1, 0, "Check frame"), dispatch="D2", inspect=True))
        self.assertEqual(self.quantity(), 0)
        self.assertFalse(self.bills()[None]["pending"])
        path = BACK + "/R1/inspect"
        self.post(path, dict(decision="Damaged", note="Cracked frame"), 200)
        self.post(path, dict(decision="Restocked", note="Try twice"), 409)
        self.assertEqual(self.quantity(), 0)
        self.post("/api/billing/" + bid + "/credits", dict(movement="R1", expected_total=23600))
        report = self.api.get("/api/profit?period=" + MONTH).json()
        self.assertEqual((report["sales"], report["cost"]), (50000, 36000))
        self.post(BACK, dict(move("R2", 1, 0, "Verify packaging"), dispatch="D1", inspect=True))
        self.post(BACK + "/R2/inspect", dict(decision="Restocked", note="Checked"), 200)
        self.assertEqual(self.quantity(), 1)


    damage_path = BACK + "/R1/damage"
    repair = dict(id="FIX1", company="home", sku=B, units=1, expected_remaining=2,
                  outcome="Repaired", note="Replaced upholstery")

    def damaged_return(self):
        self.post(BACK, dict(move("R1", 1, 2, "Check frame"), dispatch="D2", inspect=True))
        self.post(BACK + "/R1/inspect", dict(decision="Damaged", note="Cracked frame"), 200)

    def test_partial_repair_disposal_and_credit_are_independent(self):
        bid = self.post("/api/billing", BASKET)["id"]
        self.damaged_return()
        path = self.damage_path
        self.post(path, dict(self.repair, units=3), 409)
        self.post(path, dict(self.repair, sku="UNKNOWN"), 409)
        self.post(path, dict(self.repair, units=0), 422)
        self.post(path, dict(self.repair, note="  "), 422)
        self.post(path, dict(self.repair, outcome="Restocked"), 422)
        self.assertEqual(self.post(path, self.repair)["remaining"], 1)
        self.post(path, dict(self.repair, id="FIX2"), 409)
        self.post(path, dict(self.repair, expected_remaining=1), 409)
        self.post(path, dict(self.repair, id="SCRAP", expected_remaining=1,
                             outcome="Disposed", note="Bent frame"))
        self.post(path, dict(self.repair, id="FIX3", expected_remaining=1), 409)
        self.assertEqual(self.quantity(), 0)
        self.post(path, dict(self.repair, id="FIX4", sku=A, expected_remaining=1))
        self.assertEqual(self.quantity(), 1)
        ws = self.api.get("/api/workspace").json()
        chair = next(p for p in ws["products"] if p["sku"] == B)
        self.assertEqual(chair["available"], 3)
        sale = next(o for o in ws["sales"] if o["id"] == ORDER["id"])
        lines = {l["sku"]: l for l in sale["lines"]}
        self.assertEqual((lines[B]["sent"], lines[B]["returned"], lines[B]["restocked"]), (3, 2, 1))
        record = next(m for m in sale["moves"] if m["id"] == "R1")
        self.assertEqual(record["decision"], "Damaged")
        self.assertEqual({l["unresolved"] for l in record["lines"]}, {0})
        self.assertEqual({a["id"] for a in record["actions"]}, {"FIX1", "SCRAP", "FIX4"})
        self.assertEqual({a["creator"] for a in record["actions"]}, {OWNER["login"]})
        self.post("/api/billing/" + bid + "/credits", dict(movement="R1", expected_total=44600))
        self.assertEqual(self.bills()[None]["credits"][0]["cost"], 0)
        self.post(BACK, dict(move("R2", 0, 1, "Repeat"), dispatch="D2"), 409)

    def test_damage_requires_matching_company_order_role_and_inspection(self):
        self.post(BACK, dict(move("R1", 0, 2, "Check"), dispatch="D2", inspect=True))
        self.post(self.damage_path, self.repair, 409)
        self.post(BACK + "/R1/inspect", dict(decision="Restocked", note="Good"), 200)
        self.post(self.damage_path, self.repair, 409)
        self.post(BACK, dict(move("R2", 1, 0, "Check"), dispatch="D1", inspect=True))
        self.post(BACK + "/R2/inspect", dict(decision="Damaged", note="Frame"), 200)
        path = BACK + "/R2/damage"
        doc = dict(self.repair, sku=A, expected_remaining=1)
        self.post(path.replace("SO-1", "SO-2"), doc, 409)
        self.post(path, dict(doc, company="other"), 409)
        for role, expected in (("sales", 403), ("accountant", 403), ("factory", 201)):
            login = "operator." + role
            code = self.post("/api/team", dict(role=role, login=login, name="Operator"))["code"]
            with TestClient(make_app(self.url, setup_key=KEY)) as other:
                activated = other.post("/api/auth/activate", json=dict(
                    code=code, login=login, password="testing-password"))
                self.assertEqual(activated.status_code, 200)
                self.assertEqual(other.post(path, json=doc).status_code, expected)
        self.assertEqual(self.quantity(), 1)
        self.post("/api/companies", dict(name="Other shop"))
        company = self.api.get("/api/workspace").json()["user"]["org"]
        self.post(path, dict(doc, company=company), 409)

    def test_concurrent_resolution_of_last_unit(self):
        self.damaged_return()
        def send(ref):
            doc = dict(self.repair, sku=A, expected_remaining=1, id=ref)
            return self.api.post(self.damage_path, json=doc).status_code
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(send, ["A1", "A2"])), [201, 409])
        self.assertEqual(self.quantity(), 1)

    def test_damage_history_survives_encrypted_recovery_and_v09_upgrade(self):
        self.damaged_return()
        key = self.post("/api/auth/backup-key", {"password": OWNER["password"]}, 200)["code"]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "backups"
            # Capture the pre-upgrade tables in a schema 11 snapshot before any repairs.
            before = [t for t in recovery.ORDER if t != "org_damage_actions"]
            with patch.object(db, "MIGRATIONS", db.MIGRATIONS[:11]), patch.object(recovery, "ORDER", before):
                previous = recovery.capture(self.api.app.state.db, folder, True)
            self.post(self.damage_path, self.repair)
            latest = recovery.capture(self.api.app.state.db, folder, True)
            for name, count in [(previous, 0), (latest, 1)]:
                copy = recovery.recover(folder, name, key)
                with TestClient(make_app("sqlite:///" + copy.as_posix(), setup_key=KEY)) as other:
                    self.assertEqual(other.post("/api/auth/login", json=OWNER).status_code, 200)
                    data = other.get("/api/workspace").json()
                    sale = next(o for o in data["sales"] if o["id"] == ORDER["id"])
                    record = next(m for m in sale["moves"] if m["id"] == "R1")
                    self.assertEqual(len(record["actions"]), count)
                    chair = next(p for p in data["products"] if p["sku"] == B)
                    self.assertEqual(chair["available"], 2 + count)
                    doc = dict(self.repair, id="AFTER", expected_remaining=2-count)
                    self.assertEqual(other.post(self.damage_path, json=doc).status_code, 201)

    def test_inspections_and_delivery_invoices_survive_new_backup(self):
        self.post("/api/billing", dict(BASKET, dispatch="D2"))
        self.post(BACK, dict(move("R1", 1, 0, "Check packaging"), dispatch="D2", inspect=True))
        key = self.post("/api/auth/backup-key", {"password": OWNER["password"]}, 200)["code"]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "backups"
            name = recovery.capture(self.api.app.state.db, folder)
            recovered = recovery.recover(folder, name, key)
            with TestClient(make_app("sqlite:///" + recovered.as_posix(), setup_key=KEY)) as other:
                self.assertEqual(other.post("/api/auth/login", json=OWNER).status_code, 200)
                bill = other.get("/api/billing").json()[0]
                self.assertEqual(bill["dispatch"], "D2")
                self.assertFalse(bill["pending"])
                decision = dict(decision="Restocked", note="Checked")
                self.assertEqual(other.post(BACK + "/R1/inspect", json=decision).status_code, 200)
                self.assertEqual(other.get("/api/billing").json()[0]["pending"][0]["total"], 23600)
        self.assertFalse(self.bills()["D2"]["pending"])


class Forecasts(unittest.TestCase):
    def test_open_order_estimate_and_overdue_suppression(self):
        start = date(2026, 1, 1)
        def purchase(day, n, received):
            return dict(
                id=str(n), supplier="Local", due=day + timedelta(days=2),
                created_at=day.isoformat() + "T05:00:00+00:00",
                lines=[dict(units=1, received=int(received))],
                receipts=[dict(
                    delivered_on=day + timedelta(days=5),
                    created_at=(day + timedelta(days=5)).isoformat() + "T05:00:00+00:00",
                )] if received else [],
            )
        orders = [purchase(start + timedelta(days=n*6), n, True) for n in range(10)]
        today = start + timedelta(days=60)
        orders.append(purchase(today, 10, False))
        orders.append(purchase(today - timedelta(days=4), 11, False))
        orders.append(dict(purchase(today, 12, False), supplier="New supplier"))
        report = suppliers.report(orders, today)
        by_id = {r["id"]: r for r in report["deliveries"]}
        self.assertEqual(by_id["10"]["expected"], today + timedelta(days=5))
        self.assertIsNone(by_id["11"]["expected"])
        self.assertEqual(by_id["11"]["delay"], 2)
        self.assertIsNone(by_id["12"]["expected"])


    def test_forecast_only_beats_promised_date_with_prior_outcomes(self):
        start = date(2026, 1, 1)
        rows = [dict(id=str(i), supplier="Local", opened=start + timedelta(days=i*6),
                     known=start + timedelta(days=i*6+5), delay=3) for i in range(10)]
        result = suppliers.schedule_forecasts(rows)["Local"]
        self.assertEqual((result["checks"], result["buffer"], result["error_days"]), (5, 3, 0))
        for replacement in (dict(known=date(2027, 1, 1)), dict(delay=0)):
            group = [dict(r, **replacement) for r in rows]
            self.assertIsNone(suppliers.schedule_forecasts(group)["Local"]["buffer"])


class UpgradeFromV08(unittest.TestCase):
    def test_snapshot_preserves_invoice_payment_reversal_credit_and_refund(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "backups"
            original = db.engine_for("sqlite:///" + (Path(tmp) / "previous.db").as_posix())
            old_tables = [name for name in recovery.ORDER if name not in {"org_return_checks", "org_damage_actions"}]
            try:
                with patch.object(db, "MIGRATIONS", db.MIGRATIONS[:10]), patch.object(
                    recovery, "ORDER", old_tables
                ):
                    db.migrate(original)
                    with db.transaction(original, write=True) as c:
                        execute = c.exec_driver_sql
                        execute("INSERT INTO users(login,name) VALUES ('tester','Tester')")
                        execute("INSERT INTO membership VALUES ('home','tester','owner',1)")
                        recovery.initialize_key(c)
                        key = execute("SELECT encoded FROM backup_key").scalar_one()
                        execute("""INSERT INTO org_catalog(org,sku,name,kind,price,opening)
                                   VALUES ('home','C1','Chair','Finished',10000,4)""")
                        execute("""INSERT INTO org_sales VALUES ('home','S','Buyer','C1',2,10000,
                                   'Dispatched','tester','2026-10-01','tester','2026-10-04','')""")
                        execute("INSERT INTO org_sale_lines VALUES ('home','S',1,'C1',2,10000)")
                        execute("""INSERT INTO org_movements VALUES
                            ('home','D','S','Dispatch','','tester','2026-10-03'),
                            ('home','R','S','Return','Resellable','tester','2026-10-04')""")
                        execute("""INSERT INTO org_movement_lines VALUES
                            ('home','D','S','C1',2), ('home','R','S','C1',1)""")
                        item = dict(sku="C1", name="Chair", price=10000, units=2, total=20000)
                        details = json.dumps({"lines": [item]})
                        execute("""INSERT INTO org_bills VALUES
                            ('home','I','S','2026-10-03',?,20000,10000,0,0,0,20000,'tester')""", (details,))
                        execute("""INSERT INTO org_payments VALUES
                            ('home','P1','I',15000,'Bank','2026-10-03','tester'),
                            ('home','P2','I',20000,'Bank','2026-10-03','tester')""")
                        execute("""INSERT INTO org_payment_reversals VALUES
                            ('home','P1',15000,'2026-10-03','Correction','tester')""")
                        credit = json.dumps(dict(reason="Resellable", lines=[dict(item, units=1, total=10000)]))
                        execute("""INSERT INTO org_customer_credits VALUES
                            ('home','CN','I','R','2026-10-04',?,10000,5000,0,0,0,10000,'tester')""", (credit,))
                        execute("""INSERT INTO org_refunds VALUES
                            ('home','RF','I','2026-10-04',10000,'Bank','tester')""")
                    name = recovery.capture(original, folder)
            finally:
                original.dispose()
            digest = recovery.digest(folder / name)
            copy = recovery.recover(folder, name, key)
            restored = db.engine_for("sqlite:///" + copy.as_posix())
            try:
                db.migrate(restored)
                db.migrate(restored)
                with db.transaction(restored) as c:
                    scope = service.Scope(c, "home")
                    bill = office.bills(scope)[0]
                    self.assertIsNone(bill["dispatch"])
                    self.assertEqual(bill["balance"], 0)
                    self.assertEqual(len(bill["payments"]), 2)
                    self.assertEqual(bill["credits"][0]["id"], "CN")
                    self.assertEqual(bill["refunds"][0]["id"], "RF")
                    self.assertEqual(bill["pending"], [])
                    self.assertEqual(catalog.finished(scope)[0]["available"], 3)
                    self.assertEqual(office.report(scope, "2026-10")["collections"], 10000)
                self.assertEqual(recovery.digest(folder / name), digest)
            finally:
                restored.dispose()
