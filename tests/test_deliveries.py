import base64
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from backend import suppliers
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


class Forecasts(unittest.TestCase):
    def test_forecast_only_beats_promised_date_with_prior_outcomes(self):
        start = date(2026, 1, 1)
        rows = [dict(id=str(i), supplier="Local", opened=start + timedelta(days=i*6),
                     known=start + timedelta(days=i*6+5), delay=3) for i in range(10)]
        result = suppliers.schedule_forecasts(rows)["Local"]
        self.assertEqual((result["checks"], result["buffer"], result["error_days"]), (5, 3, 0))
        for replacement in (dict(known=date(2027, 1, 1)), dict(delay=0)):
            group = [dict(r, **replacement) for r in rows]
            self.assertIsNone(suppliers.schedule_forecasts(group)["Local"]["buffer"])
