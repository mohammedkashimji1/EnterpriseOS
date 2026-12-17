import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import make_app
from backend.catalog import HEADER
from backend.db import MIGRATIONS, engine_for, migrate, transaction
from tests.test_api import KEY, OWNER, ApiCase

PART = dict(sku="ND-1", name="Oak", kind="Component", opening=10, opening_cost=1250, minimum=3)
ITEM = dict(sku="TABLE-1", name="Desk", kind="Finished", price=20000, opening=2)
SALE = dict(id="SO-1", customer="Example", units=2, sku="TABLE-1", price=20000)
REASON = dict(reason="Duplicate")
PRODUCTS = "/api/products"
SALES = "/api/sales"


class CatalogTests(ApiCase):
    def load(self, client=None):
        r = (client or self.api).get("/api/workspace")
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def employee(self, role):
        login = "member." + role
        code = self.post("/api/team", dict(name="Operator", login=login, role=role))["code"]
        c = self.enterContext(TestClient(make_app(self.url, setup_key=KEY)))
        credentials = dict(login=login, password="Testing-pass-000")
        self.assertEqual(c.post("/api/auth/activate", json=dict(credentials, code=code)).status_code, 200)
        c.post("/api/auth/logout", json={})
        self.assertEqual(c.post("/api/auth/login", json=dict(credentials, role="owner")).status_code, 401)
        self.assertEqual(c.post("/api/auth/login", json=dict(credentials, role=role)).status_code, 200)
        return c

    def test_company_setup_and_product_edits(self):
        self.post("/api/companies", dict(name="Fresh"))
        self.assertEqual(self.load()["products"], [])
        self.post(PRODUCTS, ITEM)
        self.post(PRODUCTS, ITEM, 409)
        self.post(PRODUCTS, dict(ITEM, sku="OTHER"), 409)
        self.post(PRODUCTS, dict(ITEM, version=1, opening=4), 409)
        self.post(PRODUCTS, dict(ITEM, version=1, description="Oak desk", price=19900))
        self.post(PRODUCTS, dict(ITEM, version=1), 409)
        self.post(SALES, SALE, 409)
        self.assertEqual(self.load()["products"][0]["description"], "Oak desk")
        self.post("/api/companies/switch", dict(id="home"), 200)
        self.assertNotIn("TABLE-1", [p["sku"] for p in self.load()["products"]])
        self.post(SALES, SALE, 404)
        self.post("/api/companies", dict(name="Training", examples=True))
        self.assertEqual(len(self.load()["orders"]), 6)

    def test_build_with_opening_balance(self):
        self.post("/api/companies", dict(name="New factory"))
        self.post(PRODUCTS, PART)
        self.post(PRODUCTS, ITEM)
        self.post("/api/designs", dict(id="A", model="Desk", lines=[dict(sku="ND-1", units=2)]))
        self.post("/api/production", dict(id="M1", model="Desk", revision="A", quantity=3))
        self.assertEqual(self.load()["stock"][0]["available"], 4)
        self.post("/api/production/M1/complete", {}, 200)
        data = self.load()
        self.assertEqual(data["orders"], [])
        self.assertEqual(data["component_value"], 5000)
        self.assertEqual(data["costs"]["materials"], 7500)
        self.assertEqual(data["products"][0]["available"], 5)
        report = self.api.get("/api/reconciliation").json()
        self.assertEqual((report["physical_gap"], report["opening"], report["expected"]), (0,12500,0))
        self.post(SALES, dict(SALE, units=4))
        self.post("/api/production/M1/reverse", REASON, 409)
        self.post(SALES+"/SO-1/cancel", REASON, 200)
        self.post("/api/production/M1/reverse", REASON, 200)
        self.assertEqual(self.load()["stock"][0]["available"], 10)
        self.assertEqual(self.load()["component_value"], 12500)

    def test_team_permissions_and_dispatch(self):
        self.post(PRODUCTS, ITEM)
        sales = self.employee("sales")
        factory = self.employee("factory")
        w = self.load(sales)
        self.assertEqual((w["stock"],w["orders"],w["jobs"]), ([],[],[]))
        self.assertEqual(len(w["products"]), 1)
        self.assertNotIn("costs", w)
        for path in ("finished-goods","ledger","activity","team","returns","orders/PO-1041"):
            self.assertEqual(sales.get("/api/"+path).status_code, 403)
        for c in (sales,factory):
            self.assertEqual(c.post(PRODUCTS, json=PART).status_code, 403)
        self.assertEqual(factory.post(SALES, json=SALE).status_code, 403)
        self.assertEqual(sales.post(SALES, json=SALE).status_code, 201)
        self.assertEqual(sales.post(SALES+"/SO-1/dispatch", json={}).status_code, 403)
        view = self.load(factory)
        self.assertNotIn("price", view["sales"][0])
        self.assertNotIn("costs", view)
        self.assertTrue(all("opening_cost" not in p and "price" not in p for p in view["products"]))
        self.assertEqual(view["products"][0]["available"], 0)
        self.assertEqual(factory.post(SALES+"/SO-1/dispatch", json={}).status_code, 200)
        self.post(SALES+"/SO-1/dispatch", {}, 409)
        self.post(SALES+"/SO-1/cancel", REASON, 409)
        self.assertEqual(self.load()["products"][0]["on_hand"], 0)
        self.post("/api/team/member.sales", dict(role="factory", active=True), 200)
        self.assertEqual(sales.get("/api/workspace").status_code, 401)

    def test_sales_isolation_and_frozen_price(self):
        self.post(PRODUCTS, ITEM)
        self.post(SALES, SALE)
        self.post(PRODUCTS, dict(ITEM, version=1, price=30000))
        self.assertEqual(self.load()["sales"][0]["price"], 20000)
        sales = self.employee("sales")
        self.assertEqual(self.load(sales)["sales"], [])
        self.assertEqual(sales.post(SALES+"/SO-1/cancel", json=REASON).status_code, 403)
        self.post(SALES+"/SO-1/cancel", REASON, 200)
        self.assertEqual(self.load()["products"][0]["available"], 2)

    def test_competing_orders(self):
        self.post(PRODUCTS, ITEM)

        def submit(i):
            return self.api.post(SALES, json=dict(SALE, id=f"SO-{i}")).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(submit,[1,2])), [201,409])
        self.assertEqual(self.load()["products"][0]["booked"], 2)

    def test_csv_preview_and_atomic_import(self):
        url = PRODUCTS+"/import"
        csv = HEADER+'\nKIT,Kit,Component,pcs,Parts,"Blue, new",3,10.25,,1\nKIT-A,Pack,Finished,box,,,2,,129.99,1'
        initial = len(self.load()["products"])
        self.post(url, dict(content=csv, preview=True), 200)
        self.assertEqual(len(self.load()["products"]), initial)
        for bad in (csv.replace("129.99","1.234"),csv.replace("KIT-A","KIT"),csv.replace("KIT-A","WHL-05")):
            self.post(url, dict(content=bad, preview=False), 409)
        self.assertEqual(len(self.load()["products"]), initial)
        self.post(url, dict(content=csv, preview=False), 200)
        w = self.load()
        self.assertEqual(len(w["products"]), initial+2)
        self.assertEqual(w["products"][0]["price"], 12999)
        self.assertEqual(next(p for p in w["stock"] if p["sku"]=="KIT")["value"], 3075)


class UpgradeTest(unittest.TestCase):
    def test_v4_account_session_and_sku(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = engine_for("sqlite:///"+(Path(tmp)/"previous.db").as_posix())
            with transaction(db, True) as c:
                c.exec_driver_sql("CREATE TABLE migrations(version INTEGER PRIMARY KEY)")
                for i, statements in enumerate(MIGRATIONS[:4], 1):
                    for stmt in statements:
                        c.exec_driver_sql(stmt)
                    c.exec_driver_sql(f"INSERT INTO migrations VALUES ({i})")
                c.exec_driver_sql("INSERT INTO users(login,name) VALUES('pat','Pat')")
                c.exec_driver_sql("INSERT INTO membership VALUES('home','pat','owner',1)")
                c.exec_driver_sql("INSERT INTO sessions VALUES('sample','pat','home',42)")
                c.exec_driver_sql("INSERT INTO org_products VALUES('home','P','Part')")
            migrate(db)
            migrate(db)
            with transaction(db) as c:
                self.assertEqual(c.exec_driver_sql("PRAGMA foreign_keys").scalar(), 1)
                self.assertEqual(c.exec_driver_sql("SELECT role FROM sessions JOIN membership USING(org,login)").scalar(), "owner")
                self.assertEqual(c.exec_driver_sql("SELECT sku FROM org_catalog").scalar(), "P")
            db.dispose()

    def test_fresh_installation_empty_across_restarts(self):
        with tempfile.TemporaryDirectory() as tmp:
            url = "sqlite:///"+(Path(tmp)/"fresh.db").as_posix()
            with TestClient(make_app(url,setup_key=KEY)) as c:
                self.assertEqual(c.post("/api/auth/register", json=dict(OWNER,name="Example",company="My business",code=KEY)).status_code,201)
                self.assertEqual(c.get("/api/workspace").json()["products"], [])
                self.assertEqual(c.post(PRODUCTS, json=ITEM).status_code, 201)
            with TestClient(make_app(url,setup_key=KEY)) as c:
                c.post("/api/auth/login", json=OWNER)
                self.assertEqual(len(c.get("/api/workspace").json()["products"]),1)
