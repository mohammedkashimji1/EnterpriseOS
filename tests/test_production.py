import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from fastapi.testclient import TestClient

from backend.app import make_app
from backend.service import business_day
from backend.suppliers import evaluate, report
from tests.test_api import KEY, ApiCase


def build(job="MO-1", quantity=100):
    return dict(id=job, model="Aero task chair", revision="A", quantity=quantity)


class ProductionTests(ApiCase):
    path = "/api/production"

    def workspace(self):
        return self.api.get("/api/workspace").json()

    def wheel(self):
        return next(p for p in self.workspace()["stock"] if p["sku"] == "WHL-05")

    def test_reserve_complete_and_reverse(self):
        self.post(self.path, build())
        self.assertEqual(self.capacity(), 90)
        wheel = self.wheel()
        self.assertEqual(
            (wheel["available"], wheel["reserved"], wheel["on_hand"]), (450, 500, 950)
        )
        self.post(self.path, build("MO-2", 91), 409)
        self.post(self.path, build("MO-2", 90))
        self.post(self.path + "/MO-1/complete", {}, 200)
        self.post(self.path + "/MO-1/complete", {}, 409)
        wheel = self.wheel()
        self.assertEqual(
            (wheel["available"], wheel["consumed"], wheel["value"]), (0, 500, 22500000)
        )
        self.assertEqual(self.api.get(self.po).json()["lines"][0]["received"], 950)
        self.post(self.path + "/MO-2/cancel", {"reason": "Change in demand"}, 200)
        self.post(self.path + "/MO-2/complete", {}, 409)
        self.assertEqual(self.capacity(), 90)
        self.post(self.path + "/MO-1/reverse", {"reason": " "}, 422)
        self.post(self.path + "/MO-1/reverse", {"reason": "Entry error"}, 200)
        self.post(self.path + "/MO-1/reverse", {"reason": "Again"}, 409)
        self.assertEqual(self.capacity(), 190)
        self.assertEqual(self.wheel()["value"], 47500000)
        self.assertEqual(len(self.workspace()["jobs"]), 2)
        self.assertTrue(
            any(
                e["action"] == "Production reversed" and e["subject"] == "MO-1"
                for e in self.api.get("/api/activity").json()
            )
        )

    def test_competing_reservations(self):
        def attempt(i):
            return self.api.post(self.path, json=build("M" + str(i))).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(attempt, [1, 2])), [201, 409])
        self.assertEqual(len(self.workspace()["jobs"]), 1)
        self.assertEqual(self.capacity(), 90)

    def test_lots_and_isolation(self):
        self.receive("GRN-LAST", 50)
        self.post(self.path, build(quantity=200))
        self.post(self.path + "/MO-1/complete", {}, 200)
        job = self.workspace()["jobs"][0]
        wheel = next(p for p in job["parts"] if p["sku"] == "WHL-05")
        self.assertEqual(sorted(l["units"] for l in wheel["lots"]), [50, 950])
        self.post("/api/companies", dict(name="Other site"))
        self.assertFalse(self.workspace()["jobs"])
        self.assertFalse(self.workspace()["suppliers"]["deliveries"])
        self.post(self.path + "/MO-1/reverse", {"reason": "Other site"}, 404)
        self.post(self.path, build(), 404)

    def test_duplicate_and_invalid(self):
        for qty in (0, True, 2.5, -5):
            self.post(self.path, build(quantity=qty), 422)
        self.post(self.path, build(quantity=5))
        self.post(self.path, build(quantity=6), 409)
        self.assertEqual(self.capacity(), 185)
        self.post(self.path + "/MO-1/cancel", dict(reason="Test"), 200)
        self.post(self.path, build(quantity=5), 409)
        self.assertEqual(self.capacity(), 190)

    def test_roles(self):
        def sign_in(role):
            guest = self.enterContext(TestClient(make_app(self.url, setup_key=KEY)))
            code = self.post("/api/team", dict(name="Sample", login=role, role=role))[
                "code"
            ]
            self.assertEqual(
                guest.post(
                    "/api/auth/activate",
                    json=dict(login=role, code=code, password="fictional-test-only"),
                ).status_code,
                200,
            )
            return guest

        engineer = sign_in("engineer")
        store = sign_in("warehouse")
        finance = sign_in("accountant")
        self.assertEqual(engineer.post(self.path, json=build()).status_code, 201)
        self.assertIsNone(engineer.get("/api/workspace").json()["suppliers"])
        self.assertFalse(finance.get("/api/workspace").json()["jobs"])
        self.assertEqual(store.post(self.path, json=build("MO-2", 1)).status_code, 403)
        self.assertEqual(finance.post(self.path, json=build()).status_code, 403)
        completion = self.path + "/MO-1/complete"
        self.assertEqual(engineer.post(completion, json={}).status_code, 403)
        self.assertEqual(store.post(completion, json={}).status_code, 200)
        self.assertNotIn('"price"', store.get("/api/workspace").text)
        self.assertEqual(
            store.post(
                self.path + "/MO-1/reverse", json={"reason": "Error"}
            ).status_code,
            403,
        )

    def test_actual_dates(self):
        tomorrow = business_day() + timedelta(days=1)
        doc = dict(id="NEXT", lines=[dict(sku="WHL-05", units=50)])
        for d in (tomorrow, "2001-02-01"):
            self.post(self.po + "/receipts", dict(doc, delivered_on=str(d)), 409)
        self.assertIsNone(self.workspace()["suppliers"]["deliveries"][0]["delivered"])
        self.post(self.po + "/receipts", dict(doc, delivered_on=str(business_day())))
        s = self.workspace()["suppliers"]
        self.assertFalse(s["model"]["enabled"])
        self.assertTrue(all(d["risk"] is None for d in s["deliveries"]))
        row = next(o for o in s["deliveries"] if o["id"] == "PO-1041")
        self.assertEqual(row["delay"], 1)
        self.assertEqual(row["pending"], 0)


class DeliveryTests(unittest.TestCase):
    def test_known_dates_and_leakage(self):
        start = date(2025, 1, 1)
        history = []
        for i in range(50):
            opened = start + timedelta(days=5 * i)
            history.append(
                dict(
                    opened=opened,
                    known=opened + timedelta(days=2),
                    supplier="A" if i % 2 else "B",
                    band=0,
                    late=bool(i % 2),
                )
            )
        result = evaluate(history)
        self.assertTrue(result["enabled"])
        self.assertLess(result["brier"], result["baseline"])
        for h in history:
            h["known"] = date(2026, 1, 1)
        self.assertEqual(evaluate(history)["tested"], 0)

    def test_partial_and_legacy(self):
        def record(n, received):
            return dict(
                id=str(n),
                due="2026-02-03",
                supplier="Sample",
                created_at="2026-02-01T05:00:00+00:00",
                lines=[dict(units=10, received=received)],
                receipts=[
                    dict(created_at="2026-02-04T01:15:00+00:00", delivered_on=None)
                ],
            )

        data = report([record(1, 10), record(2, 5)], date(2026, 2, 6))
        row = data["suppliers"][0]
        self.assertEqual((row["completed"], row["on_time"], row["overdue"]), (1, 0, 1))
        self.assertEqual(data["model"]["training"], 0)
        self.assertTrue(data["deliveries"][-1]["estimated"])
        self.assertEqual(data["deliveries"][0]["delay"], 3)
