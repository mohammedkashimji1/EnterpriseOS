import asyncio
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import recovery
from backend.app import make_app
from backend.service import business_day
from tests.test_api import KEY, OWNER, ApiCase
from tests.test_catalog import ITEM, SALE

SELLER = dict(
    kind="Company",
    name="Test Works",
    address="1 Example Rd",
    region="29 Karnataka",
    gstin="29ABCDE1234F1Z5",
)
BUYER = dict(
    kind="Customer", name="Example", address="2 Example Rd", region="29 Karnataka"
)
BILL = dict(
    sale="SO-1",
    rate=1800,
    place="29 Karnataka",
    hsn="9403",
    unit_cost=12000,
    seller_version=1,
    buyer_version=1,
)
MONTH = business_day().isoformat()[:7]
PAST = business_day().replace(day=1) - timedelta(days=1)
LAST = PAST.isoformat()[:7]


class OfficeTests(ApiCase):
    def setup_sale(self):
        self.post("/api/products", ITEM)
        self.post("/api/sales", SALE)
        for doc in (SELLER, BUYER):
            self.post("/api/contacts", doc, 200)

    def test_tax_and_payment_concurrency(self):
        self.setup_sale()
        b = self.post("/api/billing", BILL)
        self.assertEqual(b["total"], 47200)
        self.assertEqual(len(b["id"]), 16)
        self.post("/api/billing", BILL, 409)
        self.post("/api/sales/SO-1/cancel", {"reason": "Mistake"}, 409)
        self.post("/api/contacts", dict(BUYER, address="Changed", version=1), 200)

        def submit(i):
            return self.api.post(
                "/api/payments",
                json=dict(id="P" + str(i), amount=30000, method="UPI", bill=b["id"]),
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(submit, [1, 2])), [201, 409])
        bill = self.api.get("/api/billing").json()[0]
        self.assertEqual(bill["details"]["buyer"]["address"], BUYER["address"])
        self.assertEqual(
            (bill["cgst"], bill["local_tax"], bill["igst"], bill["balance"]),
            (3600, 3600, 0, 17200),
        )
        self.post(
            "/api/payments", dict(id="P3", amount=17200, method="Cash", bill=b["id"])
        )
        self.assertEqual(self.api.get("/api/billing").json()[0]["balance"], 0)
        self.post(
            "/api/expenses",
            dict(
                id="E1",
                dated=business_day().isoformat(),
                category="Rent",
                note="Workshop",
                amount=5000,
            ),
        )
        report = self.api.get("/api/profit?period=" + MONTH).json()
        self.assertEqual(
            (report["sales"], report["tax"], report["collections"], report["net"]),
            (40000, 7200, 47200, 11000),
        )

    def test_payment_correction_preserves_history_and_reopens_balance(self):
        self.setup_sale()
        bill = self.post("/api/billing", BILL)
        paid = dict(id="P1", amount=47200, bill=bill["id"], method="Bank")
        self.post("/api/payments", paid)
        path = "/api/payments/P1/reverse"
        reason = dict(reason="Wrong reference")
        self.post(path, {}, 422)
        self.post(path, reason, 200)
        self.post(path, reason, 409)
        result = self.api.get("/api/billing").json()[0]
        self.assertEqual(result["balance"], 47200)
        self.assertEqual(result["payments"][0]["reversal_reason"], reason["reason"])
        self.post("/api/payments", paid, 409)
        self.post("/api/payments", dict(paid, id="P2", amount=30000))
        results = self.api.get("/api/profit?period=" + MONTH).json()
        self.assertEqual(
            (results["collections"], results["reversals"], results["sales"]),
            (30000, 47200, 40000),
        )

    def test_deduction_rounding_and_invalid_net(self):
        mark = dict(employee=OWNER["login"], dated=PAST.isoformat(), state="Present")
        self.post("/api/attendance", mark, 200)
        doc = dict(
            employee=OWNER["login"],
            period=LAST,
            daily=10005,
            expected_half_days=2,
            deductions=100,
            deduction_rate=1000,
        )
        self.post("/api/payroll", dict(doc, deduction_rate=10001), 422)
        self.post("/api/payroll", dict(doc, deduction_rate=10000), 409)
        self.assertEqual(self.post("/api/payroll", doc)["net"], 8904)
        record = self.api.get("/api/people?period=" + LAST).json()["wages"][0]
        self.assertEqual((record["deductions"], record["rate_amount"]), (1101, 1001))

    def test_interstate_and_company_boundary(self):
        self.setup_sale()
        self.post("/api/billing", dict(BILL, seller_version=2), 409)
        self.post("/api/billing", dict(BILL, place="27 Maharashtra"))
        bill = self.api.get("/api/billing").json()[0]
        self.assertEqual((bill["cgst"], bill["local_tax"], bill["igst"]), (0, 0, 7200))
        self.post("/api/companies", dict(name="Second company"))
        self.assertEqual(self.api.get("/api/billing").json(), [])
        self.assertEqual(self.api.get("/api/workspace").json()["contacts"], [])
        self.post(
            "/api/payments",
            dict(id="P1", bill=bill["id"], amount=100, method="Bank"),
            404,
        )

    def test_attendance_and_payroll(self):
        mark = dict(employee=OWNER["login"], dated=PAST.isoformat(), state="Half day")
        self.post("/api/attendance", mark, 200)
        self.post(
            "/api/attendance",
            dict(
                mark, dated=(PAST - timedelta(days=1)).isoformat(), state="Paid leave"
            ),
            200,
        )
        self.post(
            "/api/attendance",
            dict(mark, dated=(business_day() + timedelta(days=1)).isoformat()),
            409,
        )
        pay = dict(
            employee=OWNER["login"],
            period=LAST,
            daily=10001,
            bonus=200,
            deductions=300,
            expected_half_days=3,
        )
        self.post("/api/payroll", dict(pay, expected_half_days=4), 409)
        result = self.post("/api/payroll", pay)
        self.assertEqual(result, dict(gross=15202, net=14902))
        self.post("/api/payroll", pay, 409)
        self.post("/api/attendance", mark, 409)
        key = dict(employee=mark["employee"], period=LAST)
        self.post("/api/payroll/paid", key, 200)
        self.post("/api/payroll/paid", key, 409)
        self.assertEqual(
            self.api.get("/api/profit?period=" + LAST).json()["net"], -15202
        )

    def test_assistant_suggestions_and_unsupported_topics(self):
        self.setup_sale()
        unknown = self.post(
            "/api/advisor", dict(question="Weather next week?", period=MONTH), 200
        )
        self.assertEqual(unknown["source"], "Available topics")
        self.assertEqual(len(unknown["suggestions"]), 8)
        for question in unknown["suggestions"]:
            with self.subTest(question=question):
                answer = self.post(
                    "/api/advisor", dict(question=question, period=MONTH), 200
                )
                self.assertEqual(answer["source"], question)
                self.assertTrue(answer["lines"])

    def test_reverse_charge_and_wages_in_production(self):
        self.setup_sale()
        self.post("/api/billing", dict(BILL, reverse_charge=True))
        bill = self.api.get("/api/billing").json()[0]
        self.assertEqual(
            (bill["total"], bill["cgst"], bill["local_tax"], bill["igst"]),
            (40000, 0, 0, 0),
        )
        self.post(
            "/api/attendance",
            dict(employee=OWNER["login"], dated=PAST.isoformat(), state="Present"),
            200,
        )
        self.post(
            "/api/payroll",
            dict(
                employee=OWNER["login"],
                period=LAST,
                daily=50000,
                in_cost=True,
                expected_half_days=2,
            ),
        )
        self.assertEqual(
            self.api.get("/api/profit?period=" + LAST).json()["payroll"], 0
        )

    def test_sales_permissions_and_assistant(self):
        self.setup_sale()
        self.post("/api/billing", BILL)
        text = self.post(
            "/api/advisor",
            dict(question="Which invoices are unpaid?", period=MONTH),
            200,
        )
        self.assertIn("472.00", text["lines"][0])
        code = self.post(
            "/api/team", dict(login="sales.user", role="sales", name="User")
        )["code"]
        with TestClient(make_app(self.url, setup_key=KEY)) as c:
            c.post(
                "/api/auth/activate",
                json=dict(login="sales.user", password="test-unique-2026", code=code),
            )
            for path in [
                "billing",
                "backups",
                "counts?sku=TABLE-1",
                "people?period=" + MONTH,
                "profit?period=" + MONTH,
            ]:
                self.assertEqual(c.get("/api/" + path).status_code, 403)
            self.assertEqual(c.post("/api/contacts", json=BUYER).status_code, 403)
            for action in ("owner-code", "backup-key"):
                self.assertEqual(
                    c.post(
                        "/api/auth/" + action, json={"password": "test-unique-2026"}
                    ).status_code,
                    403,
                )
            self.assertEqual(
                c.post(
                    "/api/counts",
                    json=dict(
                        id="SC-1",
                        sku="TABLE-1",
                        previous=2,
                        counted=3,
                        reason="No access",
                    ),
                ).status_code,
                403,
            )
            self.assertEqual(
                c.post(
                    "/api/payments/P1/reverse", json=dict(reason="No access")
                ).status_code,
                403,
            )
            self.assertNotIn("gstin", c.get("/api/workspace").text)
            answer = c.post(
                "/api/advisor",
                json=dict(question="Which invoices are unpaid?", period=MONTH),
            )
            self.assertNotIn("472.00", answer.text)
            self.assertIn("Available topics", answer.text)

    def test_scheduled_snapshot_on_clean_shutdown(self):
        async def run_session():
            async with recovery.scheduler(self.api.app, enabled=True):
                await asyncio.sleep(0)

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "backups"
            with patch.object(recovery, "DIRECTORY", folder):
                asyncio.run(run_session())
                asyncio.run(run_session())
            files = recovery.snapshots(folder)
            self.assertEqual(len(files), 1)
            key = self.post(
                "/api/auth/backup-key", {"password": OWNER["password"]}, 200
            )["code"]
            recovery.recover(folder, files[0].name, key)

    def test_database_snapshot_and_verified_recovery(self):
        self.setup_sale()
        bid = self.post("/api/billing", BILL)["id"]
        self.post(
            "/api/counts",
            dict(id="SC-5", sku="TABLE-1", previous=2, counted=5, reason="Recount"),
        )
        self.post(
            "/api/payments", dict(id="SAVED", bill=bid, amount=100, method="Bank")
        )
        self.post("/api/payments/SAVED/reverse", dict(reason="Wrong ID"), 200)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "backups"
            self.api.app.state.backup_folder = folder
            name = recovery.capture(self.api.app.state.db, folder)
            self.assertTrue(name)
            self.assertIsNone(recovery.capture(self.api.app.state.db, folder))
            backup = self.post("/api/backups", {})["name"]
            self.assertEqual(len(self.api.get("/api/backups").json()["files"]), 2)
            self.assertTrue(backup.endswith(".eos"))
            self.assertFalse((folder / backup).read_bytes().startswith(b"SQLite"))
            self.assertFalse(list(folder.glob("*.sqlite")))
            with self.assertRaises(ValueError):
                recovery.recover(folder, backup, "00" * 32)
            key = self.post(
                "/api/auth/backup-key", {"password": OWNER["password"]}, 200
            )["code"]
            copy = recovery.recover(folder, backup, key)
            with TestClient(
                make_app("sqlite:///" + copy.as_posix(), setup_key=KEY)
            ) as other:
                other.cookies.update(self.api.cookies)
                self.assertEqual(other.get("/api/workspace").status_code, 401)
                self.assertEqual(
                    other.post("/api/auth/login", json=OWNER).status_code, 200
                )
                saved = other.get("/api/billing").json()[0]
                self.assertEqual(saved["total"], 47200)
                self.assertEqual(saved["balance"], 47200)
                self.assertEqual(saved["payments"][0]["reversal_reason"], "Wrong ID")
                self.assertEqual(
                    other.get("/api/counts?sku=TABLE-1").json()[0]["counted"], 5
                )
                separate = recovery.capture(other.app.state.db, folder)
                self.assertIsNotNone(separate)
                self.assertEqual(len(self.api.get("/api/backups").json()["files"]), 2)
            (folder / name).write_bytes(b"damaged test backup")
            with self.assertRaises(ValueError):
                recovery.recover(folder, name, key)
            (folder / name).with_suffix(".sha256").write_text(
                recovery.digest(folder / name), encoding="ascii"
            )
            with self.assertRaises(ValueError):
                recovery.recover(folder, name, key)
            with self.assertRaises(ValueError):
                recovery.recover(folder, "../unsafe.sqlite")
