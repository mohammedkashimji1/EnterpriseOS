import csv
from datetime import date, timedelta
from io import StringIO
import unittest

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
        live = [
            dict(id=ref, supplier=name, due=due, created_at=opened + "T01:00:00+00:00",
                 lines=[dict(units=1, received=1)],
                 receipts=[dict(delivered_on=received, created_at=known + "T05:00:00+00:00")])
            for ref, name, opened, due, received, known in rows
        ]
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

    def test_only_purchasing_roles_can_run_checks(self):
        doc = dict(company="home", content=file_of([order(0)]))
        for role, status in [("factory", 403), ("sales", 403), ("admin", 200)]:
            login = "checker." + role
            code = self.post("/api/team", dict(name="Checker", role=role, login=login))["code"]
            with TestClient(make_app(self.url, setup_key=KEY)) as client:
                self.assertEqual(client.post(self.path, json=doc).status_code, 401)
                response = client.post("/api/auth/activate", json=dict(
                    code=code, login=login, password="testing-password"))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(client.post(self.path, json=doc).status_code, status)
