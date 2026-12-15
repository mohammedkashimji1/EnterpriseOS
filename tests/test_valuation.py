import io
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import make_app
from backend.db import MIGRATIONS
from backend.version import VERSION
from local import open_when_ready
from tests.test_api import KEY, OWNER, ApiCase
from tests.test_production import build


def goods(rid="RT-1", units=5, sku="FIX-12", receipt="GRN-1037"):
    return dict(
        id=rid, receipt_id=receipt, sku=sku, units=units, reason="Damaged cartons"
    )


COST = dict(labour=150000, overhead=50000, version=0, note="Assembly and power")
CREDIT = dict(id="CN-1", amount=62500)
UNDO = dict(reason="Recorded in error")
BASE = "/api/returns"
RT = BASE + "/RT-1"
INV = "/api/orders/PO-1037"
MO = "/api/production/MO-1"
FG = "/api/finished-goods"
REC = "/api/reconciliation"


class ValuationTests(ApiCase):
    def get(self, path):
        response = self.api.get(path)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def line(self):
        return next(l for l in self.get(REC)["lines"] if l["id"] == "PO-1037")

    def finish(self, n=10):
        self.post("/api/production", build(quantity=n))
        self.post(MO + "/complete", {}, 200)

    def test_health_docs_preview_and_auth(self):
        with TestClient(make_app(self.url, setup_key=KEY)) as client:
            self.assertEqual(
                client.get("/api/health").json(),
                dict(version=VERSION, status="ok", schema_version=len(MIGRATIONS)),
            )
            for p in (REC, FG, BASE):
                self.assertEqual(client.get(p).status_code, 401)
            self.assertEqual(client.post(BASE, json=goods()).status_code, 401)
            self.assertIn("EnterpriseOS", client.get("/preview.html").text)
            self.assertIn("/api/returns/{rid}/credit", client.get("/api/docs").text)
            schema = client.get("/openapi.json").json()
            self.assertEqual(schema["info"]["version"], VERSION)
            self.assertTrue(
                schema["paths"][REC]["get"]["responses"]["200"]["content"][
                    "application/json"
                ]["schema"]
            )

    def test_completed_costs_history_and_reversal(self):
        self.post(MO + "/costs", COST, 404)
        self.post("/api/production", build(quantity=10))
        self.post(MO + "/costs", COST, 409)
        self.assertEqual(self.get(FG)["units"], 0)
        self.post(MO + "/complete", {}, 200)
        data = self.get(FG)
        self.assertEqual(
            (data["pending"], data["units"], data["materials"]), (1, 10, 4605000)
        )
        self.assertEqual(len(data["batches"][0]["lots"]), 4)
        self.post(MO + "/costs", COST)
        self.post(MO + "/costs", COST, 409)
        self.post(
            MO + "/costs",
            dict(COST, version=1, labour=150001, note="Correct time"),
            201,
        )
        data = self.get(FG)
        b = data["batches"][0]
        self.assertEqual([x["version"] for x in b["history"]], [2, 1])
        self.assertEqual((b["total"], b["unit_cost"]), (4805001, 480500))
        self.assertEqual(self.get(REC)["physical_gap"], 0)
        self.assertEqual(self.get(REC)["conversion"], 200001)
        self.post(MO + "/reverse", UNDO, 200)
        self.post(MO + "/costs", dict(COST, version=2), 409)
        self.assertEqual(self.get(REC)["physical_gap"], 0)
        data = self.get(FG)
        self.assertEqual((data["units"], data["total"], data["pending"]), (0, 0, 0))
        self.assertEqual(data["batches"][0]["total"], 4805001)

    def test_return_credit_and_unwind(self):
        self.post(BASE, goods())
        self.assertEqual(self.line()["pending_credit"], 62500)
        self.post(RT + "/credit", CREDIT, 409)
        self.post(INV + "/post", {})
        self.assertEqual(self.line()["gap"], -62500)
        self.post(RT + "/credit", dict(CREDIT, amount=62000), 409)
        self.post(RT + "/credit", CREDIT)
        self.post(RT + "/credit", dict(CREDIT, id="CN-2"), 409)
        self.assertEqual(self.get("/api/ledger")["net"], 2437500)
        self.assertEqual(self.line()["gap"], 0)
        self.assertEqual(self.line()["issues"], [])
        self.assertEqual(self.get(REC)["physical_gap"], 0)
        self.post(INV + "/reverse", UNDO, 409)
        self.post(RT + "/void", UNDO, 409)
        self.post(RT + "/reverse-credit", dict(UNDO, credit="CN-2"), 409)
        self.post(RT + "/reverse-credit", dict(UNDO, credit="CN-1"), 200)
        self.post(RT + "/credit", CREDIT, 409)
        self.post(RT + "/credit", dict(CREDIT, id="CN-2"))
        self.post(RT + "/reverse-credit", dict(UNDO, credit="CN-1"), 409)
        self.post(RT + "/reverse-credit", dict(UNDO, credit="CN-2"), 200)
        self.post(RT + "/void", UNDO, 200)
        self.post(RT + "/void", UNDO, 409)
        self.post(RT + "/credit", CREDIT, 409)
        self.assertEqual(self.line()["pending_credit"], 0)
        self.assertEqual(self.get("/api/ledger")["net"], 2500000)
        self.post(INV + "/reverse", UNDO)
        self.assertEqual(self.get("/api/ledger")["net"], 0)
        self.assertEqual(self.get("/api/ledger")["turnover"], 5250000)
        self.assertEqual(self.get(REC)["physical_gap"], 0)
        self.assertEqual(len(self.get(BASE)["items"][0]["history"]), 2)

    def test_returns_respect_claims_and_net_quantity(self):
        self.post("/api/production", build(quantity=190))
        self.post(BASE, goods(units=11), 409)
        self.post(BASE, goods(units=10))
        self.post(BASE, goods("RT-2", 1), 409)
        self.post(MO + "/complete", {}, 200)
        self.post(BASE, goods("RT-3", 1), 409)
        self.assertEqual(self.get(REC)["physical_gap"], 0)
        self.post(MO + "/reverse", UNDO, 200)
        self.assertEqual(self.capacity(), 190)
        self.post(BASE, goods("RT-4", 8, "WHL-05", "GRN-1041"))
        self.assertEqual(self.capacity(), 188)
        order = self.get(self.po)
        self.assertEqual(order["lines"][0]["received"], 950)
        self.assertEqual(order["returned_value"], 400000)
        self.receive(units=51, code=409)
        self.receive(units=50)
        self.assertEqual(self.capacity(), 190)
        self.assertEqual(self.get(REC)["physical_gap"], 0)

    def test_fifo_across_receipt_prices(self):
        self.post(BASE, goods(units=199))
        self.post(
            "/api/orders",
            dict(
                id="P2",
                supplier="Other supplier",
                due="2027-01-01",
                lines=[dict(sku="FIX-12", name="Fastener kit", units=10, price=18000)],
            ),
        )
        self.post(
            "/api/orders/P2/receipts",
            dict(id="R2", lines=[dict(sku="FIX-12", units=10)]),
        )
        self.finish(3)
        b = self.get(FG)["batches"][0]
        self.assertEqual(b["materials"], 460500 * 3 + 2 * 5500)
        self.assertEqual(
            sorted(r["value"] for r in b["lots"] if r["sku"] == "FIX-12"),
            [12500, 36000],
        )
        self.post(BASE, goods("R3", 1), 409)
        self.post(BASE, goods("R3", 9, receipt="R2"), 409)
        self.post(BASE, goods("R3", 8, receipt="R2"))
        self.assertEqual(self.get(REC)["physical_gap"], 0)
        self.assertEqual(self.capacity(), 0)

    def test_competing_reservations_and_returns(self):
        with ThreadPoolExecutor(2) as pool:
            futures = [
                pool.submit(self.api.post, path, json=doc)
                for path, doc in [
                    (BASE, goods(units=100)),
                    ("/api/production", build(quantity=110)),
                ]
            ]
            self.assertEqual(
                sorted(f.result().status_code for f in futures), [201, 409]
            )
        self.assertGreaterEqual(self.capacity(), 0)
        self.assertEqual(self.get(REC)["physical_gap"], 0)

    def test_invalid_types_duplicate_and_competing_costs(self):
        self.finish()
        for invalid in (True, -1, 1.5, "123"):
            self.post(BASE, goods(units=invalid), 422)
            self.post(MO + "/costs", dict(COST, overhead=invalid), 422)
        self.post(BASE, dict(goods(), org="other"), 422)
        self.post(BASE, goods(receipt="GRN-1041"), 404)
        self.post(BASE, goods())
        self.post(BASE, goods(), 409)
        with ThreadPoolExecutor(2) as pool:
            responses = list(
                pool.map(
                    lambda n: self.api.post(MO + "/costs", json=dict(COST, labour=n)),
                    [0, 1],
                )
            )
            self.assertEqual(sorted(r.status_code for r in responses), [201, 409])
        self.assertEqual(len(self.get(FG)["batches"][0]["history"]), 1)

    def test_roles_persistence_and_tenant_boundaries(self):
        self.finish()
        self.post(MO + "/costs", COST)
        self.post(BASE, goods())
        self.post(INV + "/post", {})
        for role in ("warehouse", "accountant", "engineer"):
            guest = self.enterContext(TestClient(make_app(self.url, setup_key=KEY)))
            code = self.post("/api/team", dict(name="Sample", login=role, role=role))[
                "code"
            ]
            self.assertEqual(
                guest.post(
                    "/api/auth/activate",
                    json=dict(login=role, code=code, password="for-test-only-123"),
                ).status_code,
                200,
            )
            self.assertEqual(guest.post(RT + "/void", json=UNDO).status_code, 403)
            if role == "accountant":
                self.assertEqual(guest.post(BASE, json=goods()).status_code, 403)
                self.assertEqual(
                    guest.post(RT + "/credit", json=CREDIT).status_code, 201
                )
                self.assertEqual(guest.get(FG).json()["materials"], 4605000)
                self.assertEqual(guest.get(REC).status_code, 200)
            else:
                self.assertEqual(guest.get(REC).status_code, 403)
                self.assertEqual(
                    guest.post(RT + "/credit", json=CREDIT).status_code, 403
                )
                self.assertEqual(guest.post(MO + "/costs", json=COST).status_code, 403)
                self.assertNotIn("total", guest.get(FG).json())
                self.assertNotIn("history", guest.get(FG).text)
                self.assertNotIn("returned_value", guest.get("/api/workspace").text)
                if role == "engineer":
                    self.assertEqual(guest.get(BASE).status_code, 403)
                else:
                    self.assertNotIn("price", guest.get(BASE).text)
                    self.assertNotIn("amount", guest.get(BASE).text)
        with TestClient(make_app(self.url, setup_key=KEY)) as client:
            self.assertEqual(
                client.post("/api/auth/login", json=OWNER).status_code, 200
            )
            self.assertEqual(client.get(BASE).json()["items"][0]["credit"], "CN-1")
            self.assertEqual(client.get(FG).json()["total"], 4805000)
        self.post("/api/companies", dict(name="Other firm"))
        self.assertEqual(self.get(REC)["expected"], 0)
        self.assertEqual(self.get(FG)["batches"], [])
        self.assertEqual(self.get(BASE)["lots"], [])
        self.post(RT + "/void", UNDO, 404)
        self.post(MO + "/costs", COST, 404)


class LauncherTests(unittest.TestCase):
    def test_do_not_open_previous_api_version(self):
        def stub(version):
            return io.BytesIO(
                json.dumps(
                    {"info": {"title": "EnterpriseOS", "version": version}}
                ).encode()
            )

        with patch("local.webbrowser.open") as opened:
            with patch("local.urlopen", return_value=stub("0.3.0")):
                with self.assertRaisesRegex(SystemExit, "older"):
                    open_when_ready(8501, 1)
            opened.assert_not_called()
            with patch(
                "local.urlopen",
                side_effect=[stub(VERSION), io.BytesIO(b'{"status":"ok"}')],
            ):
                self.assertTrue(open_when_ready(8501, 1))
            opened.assert_called_once_with("http://127.0.0.1:8501")

    def test_demo_uses_business_date(self):
        from backend.demo import seed

        with (
            patch("backend.demo.business_day", return_value=date(2030, 1, 1)),
            patch("backend.demo.run") as run,
            patch("backend.demo.create_order") as create,
            patch("backend.demo.add_document"),
            patch("backend.demo.review"),
            patch("backend.demo.create_bom"),
        ):
            run.return_value.first.return_value = None
            from unittest.mock import MagicMock

            seed(MagicMock())
            self.assertEqual(create.call_args.args[1].due, date(2029, 12, 31))
