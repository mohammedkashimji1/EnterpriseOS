import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

from backend import recovery
from backend.app import make_app
from tests.test_api import KEY, OWNER, ApiCase
from tests.test_catalog import ITEM, SALE
from tests.test_office import BILL, BUYER, MONTH, SELLER

A = ITEM["sku"]
B = "CHAIR-1"
LINES = [dict(sku=A, price=20000, units=2), dict(sku=B, price=10000, units=3)]
ORDER = dict(id="SO-1", customer="Example", lines=LINES)
BASE = "/api/sales/SO-1"
SEND = BASE + "/dispatch"
BACK = BASE + "/returns"
BASKET = dict(
    sale="SO-1",
    place="29 Karnataka",
    seller_version=1,
    buyer_version=1,
    lines=[
        dict(sku=A, rate=1800, hsn="9403", unit_cost=12000),
        dict(sku=B, rate=500, hsn="9401", unit_cost=4000),
    ],
)


def move(ref, a=0, b=0, reason=None):
    doc = dict(
        id=ref, lines=[dict(sku=sku, units=q) for sku, q in [(A, a), (B, b)] if q]
    )
    if reason:
        doc["reason"] = reason
    return doc


class FulfilmentTests(ApiCase):
    def setup_items(self):
        self.post("/api/products", ITEM)
        self.post(
            "/api/products", dict(ITEM, sku=B, name="Chair", price=10000, opening=5)
        )
        for party in (SELLER, BUYER):
            self.post("/api/contacts", party, 200)

    def stock(self, sku):
        items = self.api.get("/api/workspace").json()["products"]
        p = next(p for p in items if p["sku"] == sku)
        return p["on_hand"], p["booked"], p["available"]

    def bill(self):
        return self.api.get("/api/billing").json()[0]

    def test_booking_atomicity_and_split_dispatch(self):
        self.setup_items()
        self.post("/api/sales", dict(ORDER, lines=[LINES[0], LINES[0]]), 422)
        self.post(
            "/api/sales", dict(ORDER, lines=[LINES[0], dict(LINES[1], units=7)]), 409
        )
        self.assertEqual(self.stock(A), (2, 0, 2))
        self.post("/api/sales", ORDER)
        self.assertEqual(self.stock(B), (5, 3, 2))
        self.post(SEND, move("D1", 1, 4), 409)
        self.assertEqual(self.stock(A), (2, 2, 0))
        self.assertEqual(self.post(SEND, move("D1", 1, 2), 200)["state"], "Partial")
        self.post(SEND, move("D1", 1), 409)
        self.post(SEND, dict(move("STALE", 1), expected_moves=0), 409)
        self.post(BASE + "/cancel", dict(reason="Duplicate"), 409)
        self.assertEqual(self.stock(A), (1, 1, 0))
        self.assertEqual(self.stock(B), (3, 1, 2))
        self.post(BACK, move("R1", 2, 0, "Too many"), 409)
        self.post(BACK, move("R1", 1, 0, "Unopened"))
        self.assertEqual(self.stock(A), (2, 1, 1))
        self.post(BACK, move("R2", 1, 0, "Again"), 409)
        self.assertEqual(self.post(SEND, move("D2", 1, 1), 200)["state"], "Dispatched")
        self.assertEqual(self.stock(A), (1, 0, 1))
        self.assertEqual(self.stock(B), (2, 0, 2))
        self.post(SEND, move("D3", 1), 409)

    def test_cancel_releases_every_line(self):
        self.setup_items()
        self.post("/api/sales", ORDER)
        self.post(BASE + "/cancel", dict(reason="Duplicate"), 200)
        self.assertEqual(self.stock(A), (2, 0, 2))
        self.assertEqual(self.stock(B), (5, 0, 5))
        self.post(BACK, move("R", 1, 0, "Unopened"), 409)

    def test_concurrent_dispatch_and_credit(self):
        self.setup_items()
        self.post("/api/sales", ORDER)

        def dispatch(i):
            return self.api.post(SEND, json=move(f"D{i}", 2)).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(dispatch, [1, 2])), [200, 409])
        self.post(BACK, move("R1", 1, 0, "Unopened"))
        bid = self.post("/api/billing", BASKET)["id"]

        def credit(_):
            return self.api.post(
                f"/api/billing/{bid}/credits",
                json=dict(movement="R1", expected_total=23600),
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(credit, [1, 2])), [201, 409])
        self.assertEqual(len(self.bill()["credits"]), 1)

    def test_mixed_tax_payment_credit_refund_and_restore(self):
        self.setup_items()
        self.post("/api/sales", ORDER)
        self.post("/api/billing", BILL, 409)
        self.post("/api/billing", dict(BASKET, lines=BASKET["lines"][:1]), 409)
        bid = self.post("/api/billing", BASKET)["id"]
        self.assertEqual(self.bill()["total"], 78700)
        self.post(SEND, {}, 200)
        payment = dict(id="PAY1", amount=78700, bill=bid, method="Bank")
        self.post("/api/payments", payment)
        self.post(BACK, move("R1", 1, 1, "Boxes unopened"))
        self.assertEqual(self.bill()["balance"], 0)
        self.assertEqual(self.bill()["pending"][0]["total"], 34100)
        credit = f"/api/billing/{bid}/credits"
        self.post(credit, dict(movement="R1", expected_total=1), 409)
        note = self.post(credit, dict(movement="R1", expected_total=34100))
        self.assertEqual(self.bill()["balance"], -34100)
        self.post("/api/refunds", dict(payment, id="RF1", amount=34101), 409)
        self.post("/api/refunds", dict(payment, id="RF1", amount=34100))
        self.assertEqual(self.bill()["balance"], 0)
        self.post("/api/payments/PAY1/reverse", dict(reason="No"), 409)
        report = self.api.get("/api/profit?period=" + MONTH).json()
        self.assertEqual(
            (
                report["sales"],
                report["cost"],
                report["tax"],
                report["net"],
                report["collections"],
            ),
            (40000, 20000, 4600, 20000, 44600),
        )
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "backups"
            key = self.post(
                "/api/auth/backup-key", {"password": OWNER["password"]}, 200
            )["code"]
            name = recovery.capture(self.api.app.state.db, folder)
            path = recovery.recover(folder, name, key)
            with TestClient(
                make_app("sqlite:///" + path.as_posix(), setup_key=KEY)
            ) as other:
                self.assertEqual(
                    other.post("/api/auth/login", json=OWNER).status_code, 200
                )
                saved = other.get("/api/billing").json()[0]
                self.assertEqual(saved["credits"][0]["id"], note["id"])
                self.assertEqual(
                    (saved["balance"], len(saved["details"]["lines"])), (0, 2)
                )

    def test_credits_round_to_original_paise(self):
        self.post("/api/products", dict(ITEM, opening=3, price=103))
        for party in (SELLER, BUYER):
            self.post("/api/contacts", party, 200)
        self.post("/api/sales", dict(SALE, units=3, price=103))
        self.post(SEND, {}, 200)
        bill = self.post(
            "/api/billing", dict(BILL, unit_cost=80, place="27 Maharashtra")
        )
        for n in range(3):
            self.post(BACK, move(f"R{n}", 1, 0, "Resellable"))
            pending = self.bill()["pending"][0]
            self.post(
                "/api/billing/" + bill["id"] + "/credits",
                dict(movement=pending["movement"], expected_total=pending["total"]),
            )
        result = self.bill()
        self.assertEqual(sum(c["total"] for c in result["credits"]), bill["total"])
        self.assertEqual(result["balance"], 0)
        self.assertEqual(self.api.get("/api/profit?period=" + MONTH).json()["net"], 0)

    def test_restricted_roles_and_tenants(self):
        self.setup_items()
        self.post("/api/sales", ORDER)
        bid = self.post("/api/billing", BASKET)["id"]
        code = self.post(
            "/api/team", dict(role="factory", login="factory.test", name="Factory")
        )["code"]
        with TestClient(make_app(self.url, setup_key=KEY)) as c:
            c.post(
                "/api/auth/activate",
                json=dict(code=code, login="factory.test", password="example-test-123"),
            )
            self.assertEqual(c.post(SEND, json=move("D1", 1)).status_code, 200)
            self.assertEqual(
                c.post(BACK, json=move("R1", 1, 0, "Unopened")).status_code, 201
            )
            self.assertNotIn("price", str(c.get("/api/workspace").json()["sales"]))
            self.assertEqual(
                c.post(
                    f"/api/billing/{bid}/credits",
                    json=dict(movement="R1", expected_total=23600),
                ).status_code,
                403,
            )
        self.post("/api/companies", dict(name="New business"))
        self.post(BACK, move("R1", 1, 0, "Unopened"), 404)
        self.post(
            f"/api/billing/{bid}/credits",
            dict(movement="R1", expected_total=23600),
            404,
        )
