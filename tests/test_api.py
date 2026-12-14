import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from backend.app import make_app

OWNER = dict(login="demo.owner", password="test-only-phrase-111")
KEY = "test-activation-code"


class ApiCase(unittest.TestCase):
    def setUp(self):
        pg_url = os.getenv("ENTERPRISEOS_TEST_POSTGRES")
        if pg_url:
            # Only the randomly named test schema is ever dropped.
            schema = "test_" + uuid4().hex
            engine = create_engine(pg_url)
            with engine.begin() as conn:
                conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')

            def cleanup():
                with engine.begin() as conn:
                    conn.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
                engine.dispose()

            self.addCleanup(cleanup)
            self.url = make_url(pg_url).update_query_dict(
                {"options": "-csearch_path=" + schema}
            )
        else:
            folder = self.enterContext(tempfile.TemporaryDirectory())
            self.url = "sqlite:///" + (Path(folder) / "test.db").as_posix()
        self.api = self.enterContext(
            TestClient(make_app(self.url, demo=True, setup_key=KEY))
        )
        self.post(
            "/api/auth/register",
            dict(**OWNER, name="Example owner", company="Aero Works", code=KEY),
        )
        self.po = "/api/orders/PO-1041"

    def post(self, endpoint, doc, code=201):
        result = self.api.post(endpoint, json=doc)
        self.assertEqual(result.status_code, code, result.text)
        return result.json()

    def receive(self, rid="R1", units=50, code=201):
        return self.post(
            self.po + "/receipts",
            dict(id=rid, lines=[dict(sku="WHL-05", units=units)]),
            code,
        )

    def capacity(self):
        return self.api.get(
            "/api/plan",
            params=dict(model="Aero task chair", revision="A", quantity=200),
        ).json()["feasible"]


class ApiTests(ApiCase):
    def test_shortage_affects_planning_and_review(self):
        self.assertEqual(self.capacity(), 190)
        self.assertEqual(self.api.get(self.po).json()["variance"], 2500000)
        self.post(self.po + "/review", {}, 409)
        self.assertEqual(self.receive()["status"], "Ready")
        self.assertEqual(self.capacity(), 200)
        self.assertEqual(self.post(self.po + "/review", {}, 200)["status"], "Approved")
        self.post(self.po + "/review", {}, 409)

    def test_retry_and_restart(self):
        self.receive(units=10)
        self.receive(units=10, code=409)
        with TestClient(make_app(self.url, demo=True, setup_key=KEY)) as second:
            self.assertEqual(
                second.post("/api/auth/login", json=OWNER).status_code, 200
            )
            self.assertEqual(second.get(self.po).json()["lines"][0]["received"], 960)
            self.assertEqual(len(second.get("/api/workspace").json()["orders"]), 6)

    def test_overlapping_receipts(self):
        def deliver(i):
            return self.api.post(
                self.po + "/receipts",
                json={"id": "R" + str(i), "lines": [{"sku": "WHL-05", "units": 40}]},
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(deliver, [1, 2])), [201, 409])
        self.assertEqual(self.api.get(self.po).json()["lines"][0]["received"], 990)

    def test_multiline_and_rollback(self):
        lines = [dict(sku=s, name=s, units=10, price=100) for s in ("A", "B")]
        self.post(
            "/api/orders",
            dict(id="PO-A", supplier="Test", due="2027-01-01", lines=lines),
        )
        po = "/api/orders/PO-A"
        shipment = [dict(sku="A", units=10), dict(sku="B", units=11)]
        self.post(po + "/receipts", dict(id="GRN-A", lines=shipment), 409)
        self.assertFalse(self.api.get(po).json()["receipts"])
        shipment[1]["units"] = 10
        self.post(po + "/receipts", dict(id="GRN-A", lines=shipment))
        bill = [dict(line, price=price) for line, price in zip(shipment, [90, 110])]
        self.post(po + "/invoices", dict(id="I-A", lines=bill[:1]), 409)
        record = self.post(po + "/invoices", dict(id="I-A", lines=bill))
        self.assertEqual(record["variance"], 0)
        self.assertEqual(record["status"], "On hold")
        self.assertEqual(len(record["issues"]), 2)
        self.post(po + "/invoices", dict(id="I-B", lines=bill), 409)

    def test_frozen_revision(self):
        spec = dict(
            model="Aero task chair", id="B", lines=[dict(sku="WHL-05", units=6)]
        )
        self.post("/api/designs", spec)
        self.post("/api/designs", spec, 409)
        self.assertEqual(self.capacity(), 190)
        self.assertEqual(
            self.api.get(
                "/api/plan",
                params=dict(model=spec["model"], revision="B", quantity=200),
            ).json()["feasible"],
            158,
        )

    def test_validation(self):
        for units in (0, -1, True, 1.1, "50"):
            self.receive(units=units, code=422)
        self.assertEqual(self.api.get("/api/orders/MISSING").status_code, 404)
        self.assertEqual(
            self.api.post(
                self.po + "/review", json={}, headers={"Origin": "https://example.org"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.api.get("/api/workspace", headers={"Host": "example.org"}).status_code,
            400,
        )
