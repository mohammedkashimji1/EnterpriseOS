import csv
from datetime import date, timedelta
from io import StringIO
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import delivery_history as history, suppliers
from backend.app import make_app
from backend.service import Conflict
from tests.test_api import ApiCase, KEY


START = date(2024, 1, 1)
TODAY = date(2026, 1, 1)


def order(n, offset=3, supplier="Metals, Ltd", lag=0):
    opened = START + timedelta(days=n * 10)
    due = opened + timedelta(days=4)
    received = due + timedelta(days=offset)
    known = received + timedelta(days=lag)
    return [f"PO-{n}", supplier, *[d.isoformat() for d in (opened, due, received, known)]]


def purchase(row):
    ref, name, opened, due, received, known = row
    return dict(
        id=ref, supplier=name, due=due, created_at=opened + "T01:00:00+00:00",
        lines=[dict(units=1, received=1)],
        receipts=[dict(delivered_on=received, created_at=known + "T05:00:00+00:00")],
    )


def file_of(rows):
    buf = StringIO()
    writer = csv.writer(buf)
    writer.writerow(history.HEADER)
    writer.writerows(rows)
    return "\ufeff" + buf.getvalue()


class HistoryChecks(unittest.TestCase):
    def test_forecast_counts_early_arrivals_as_date_errors(self):
        # The first five orders establish a three-day buffer. The last one
        # arrives two days early, missing the adjusted date by five days.
        rows = [order(n) for n in range(9)] + [order(9, -2)]
        records = history.read_history(file_of(rows[::-1]), TODAY)
        result = suppliers.schedule_forecasts(records)["Metals, Ltd"]
        self.assertEqual(result["checks"], 5)
        self.assertEqual(result["error_days"], 1)
        self.assertEqual(result["promised_error"], 2.8)
        self.assertEqual(result["buffer"], 3)
        live = list(map(purchase, rows))
        report = suppliers.report(live, TODAY)
        self.assertEqual(report["suppliers"][0]["forecast"], result)
        self.assertEqual(report["suppliers"][0]["on_time"], 1)
        self.assertEqual(report["suppliers"][0]["late_days"], 27)

    def test_late_entry_same_day_and_unhelpful_buffer(self):
        rows = [order(n) for n in range(10)]
        rows[4][-1] = rows[5][2]
        records = history.read_history(file_of(rows), TODAY)
        result = suppliers.schedule_forecasts(records)["Metals, Ltd"]
        self.assertEqual(result["checks"], 4)
        self.assertIsNone(result["buffer"])
        rows = [order(n, -1) for n in range(12)]
        result = suppliers.schedule_forecasts(history.read_history(file_of(rows), TODAY))["Metals, Ltd"]
        self.assertEqual((result["error_days"], result["promised_error"]), (1, 1))
        self.assertIsNone(result["buffer"])

    def test_multi_supplier_rolling_windows_and_risk(self):
        rows = [order(i, 3 if i % 2 else -1, "Late" if i % 2 else "Early") for i in range(80)]
        data = history.read_history(file_of(rows), TODAY + timedelta(days=100))
        forecast = suppliers.schedule_forecasts(data)
        self.assertEqual(forecast["Late"]["samples"], 30)
        self.assertEqual(forecast["Late"]["checks"], 35)
        self.assertEqual(forecast["Late"]["buffer"], 3)
        self.assertIsNone(forecast["Early"]["buffer"])
        self.assertTrue(suppliers.evaluate(data)["enabled"])

    def test_recent_ties_and_losses_withhold_an_outdated_buffer(self):
        # Older deliveries were consistently three days late. The rolling
        # median is still three even after ten consecutive on-time deliveries.
        for late, latest_error in [(0, 3), (5, 1.5), (6, 1.2)]:
            with self.subTest(late=late):
                rows = [order(n, 3 if n < 25 + late else 0) for n in range(35)]
                records = history.read_history(file_of(rows[::-1]), TODAY)
                result = suppliers.schedule_forecasts(records)["Metals, Ltd"]
                self.assertLess(result["error_days"], result["promised_error"])
                self.assertEqual(result["recent_checks"], 10)
                self.assertEqual(result["recent_error_days"], latest_error)
                self.assertEqual(result["recent_promised_error"], 3 * late / 10)
                self.assertEqual((result["better"], result["tied"], result["worse"]),
                                 (20 + late, 0, 10 - late))
                self.assertEqual(result["reason"], "improved" if late > 5 else "recent_no_gain")
                self.assertEqual(result["buffer"], 3 if late > 5 else None)
                pending = dict(purchase(order(35)), lines=[dict(units=1, received=0)], receipts=[])
                report = suppliers.report([*map(purchase, rows), pending], START + timedelta(days=350))
                self.assertEqual(report["suppliers"][0]["forecast"], result)
                expected = START + timedelta(days=357) if late > 5 else None
                self.assertEqual(report["deliveries"][0]["expected"], expected)

    def test_company_exclusions_and_split_receipts_are_counted_per_order(self):
        purchases = [purchase(order(n)) for n in range(7)]
        purchases[0]["lines"][0]["units"] = 2
        purchases[1]["receipts"][0]["delivered_on"] = None
        purchases[2]["receipts"] = []
        purchases[3]["due"] = "2023-01-01"
        purchases[4]["receipts"][0]["delivered_on"] = "2023-01-01"
        purchases[5]["receipts"][0]["created_at"] = "2026-01-01T19:00:00+00:00"
        purchases[6]["receipts"].append(dict(
            delivered_on="2024-03-02", created_at="2024-03-10T10:00:00+00:00"))
        with patch("backend.delivery_history.business_day", return_value=TODAY):
            result = history.evaluate_company(purchases)
        self.assertEqual(result["excluded"], dict(open=1, missing_dates=2, invalid_dates=3))
        self.assertEqual(result["orders"], 1)
        self.assertEqual(result["suppliers"][0]["reason"], "insufficient")
        self.assertEqual(result["risk"]["training"], 1)
        self.assertEqual(result["first_order"], result["last_order"])
        self.assertEqual(result["first_order"], START + timedelta(days=60))

    def test_invalid_input_is_rejected_before_scoring(self):
        valid = order(1)
        bad = [
            [], [valid, valid], [valid, ["po-1", *valid[1:]]],
            [valid[:-1]], [valid + ["extra"]], [["", *valid[1:]]],
            [[valid[0], " ", *valid[2:]]],
        ]
        for i, value in [(2, "2024-02-30"), (3, "20240120"), (3, "2023-01-01"),
                         (4, "2023-01-01"), (5, "2024-01-11"), (5, "2026-01-02")]:
            broken = valid.copy()
            broken[i] = value
            bad.append([broken])
        for raw in ["sku,name\n", file_of([]) + '"unclosed', "₹" * 170000, *map(file_of, bad)]:
            with self.subTest(size=len(raw)), self.assertRaises(Conflict):
                history.read_history(raw, TODAY)
        over_limit = file_of([[str(i), *valid[1:]] for i in range(5001)])
        with self.assertRaisesRegex(Conflict, "5,000"):
            history.read_history(over_limit, TODAY)


class DeliveryHistoryApi(ApiCase):
    path = "/api/suppliers/evaluate"
    review = "/api/suppliers/review"

    def test_read_only_evaluation_and_company_guard(self):
        def workspace():
            data = self.api.get("/api/workspace").json()
            return data["orders"], data["stock"], data["suppliers"]
        before = workspace()
        doc = dict(company="home", content=file_of([order(i) for i in range(10)]))
        self.post(self.path, dict(doc, company="elsewhere"), 409)
        self.post(self.path, dict(doc, content=file_of([order(1), order(1)])), 409)
        result = self.post(self.path, doc, 200)
        self.assertEqual(result["orders"], 10)
        self.assertEqual(result["suppliers"][0]["buffer"], 3)
        self.assertNotIn("PO-1", str(result))
        self.assertEqual(before, workspace())

    def test_review_matches_saved_orders_and_never_crosses_companies(self):
        self.post("/api/companies", dict(name="Purchasing test"))
        def workspace():
            return self.api.get("/api/workspace").json()
        doc = dict(company=workspace()["user"]["org"])
        self.post(self.review, dict(company="home"), 409)
        self.post(self.review, dict(doc, content="unexpected"), 422)
        stale = self.api.post(self.review, json=doc, headers={"X-Workspace": "demo.owner:home"})
        self.assertEqual(stale.status_code, 409)
        empty = self.post(self.review, doc, 200)
        self.assertEqual((empty["orders"], empty["first_order"], empty["suppliers"]), (0, None, []))
        rows = [order(i) for i in range(10)]
        for ref, name, opened, due, delivered, known in rows:
            line = dict(sku="M-1", units=1)
            with patch("backend.service.now", return_value=opened + "T03:00:00+00:00"):
                self.post("/api/orders", dict(id=ref, supplier=name, due=due,
                                             lines=[dict(line, price=100, name="Part")]))
            with patch("backend.service.now", return_value=known + "T04:00:00+00:00"):
                self.post("/api/orders/" + ref + "/receipts",
                          dict(id="R-" + ref, delivered_on=delivered, lines=[line]))
        before = workspace()
        saved = self.post(self.review, doc, 200)
        csv_result = self.post(self.path, dict(doc, content=file_of(rows)), 200)
        self.assertEqual(saved["excluded"], dict(open=0, missing_dates=0, invalid_dates=0))
        self.assertEqual(dict(saved, excluded=None), csv_result)
        self.assertEqual(saved["suppliers"][0]["buffer"], 3)
        self.assertNotIn("PO-", str(saved))
        self.assertNotIn("price", str(saved))
        after = workspace()
        for key in ("orders", "stock", "suppliers"):
            self.assertEqual(before[key], after[key])
        self.post("/api/companies/switch", dict(id="home"), 200)
        self.post(self.review, doc, 409)
        other = self.post(self.review, dict(company="home"), 200)
        self.assertNotIn("Metals, Ltd", str(other))
        self.assertEqual(other["orders"] + sum(other["excluded"].values()), len(workspace()["orders"]))

    def test_only_purchasing_roles_can_run_checks(self):
        doc = dict(company="home", content=file_of([order(0)]))
        for role, status in [("factory", 403), ("sales", 403), ("admin", 200)]:
            login = "checker." + role
            code = self.post("/api/team", dict(name="Checker", role=role, login=login))["code"]
            with TestClient(make_app(self.url, setup_key=KEY)) as client:
                self.assertEqual(client.post(self.path, json=doc).status_code, 401)
                self.assertEqual(client.post(self.review, json={"company": "home"}).status_code, 401)
                response = client.post("/api/auth/activate", json=dict(
                    code=code, login=login, password="testing-password"))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(client.post(self.path, json=doc).status_code, status)
                self.assertEqual(client.post(self.review, json={"company": "home"}).status_code, status)
