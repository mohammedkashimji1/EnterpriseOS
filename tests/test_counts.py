from concurrent.futures import ThreadPoolExecutor

from tests.test_api import ApiCase
from tests.test_catalog import ITEM, PART, SALE
from tests.test_production import build
from tests.test_valuation import goods


def count(sku, previous, counted, ref="SC-1", cost=0):
    return dict(
        id=ref,
        sku=sku,
        previous=previous,
        counted=counted,
        unit_cost=cost,
        reason="Physical count",
    )


class CountTests(ApiCase):
    def product(self, sku):
        return next(
            p
            for p in self.api.get("/api/workspace").json()["products"]
            if p["sku"] == sku
        )

    def reconcile(self):
        result = self.api.get("/api/reconciliation").json()
        self.assertEqual(result["physical_gap"], 0)
        self.assertEqual(
            result["components"],
            self.api.get("/api/workspace").json()["component_value"],
        )
        return result

    def test_stock_reservations_and_audit(self):
        self.post("/api/products", ITEM)
        self.post("/api/sales", SALE)
        self.post("/api/counts", count("TABLE-1", 2, 1), 409)
        self.post("/api/counts", count("TABLE-1", 2, 4))
        self.assertEqual(self.product("TABLE-1")["available"], 2)
        self.post("/api/counts", count("TABLE-1", 2, 3, "SC-2"), 409)
        self.post("/api/counts", count("TABLE-1", 4, 3), 409)
        self.post("/api/sales/SO-1/dispatch", {}, 200)
        self.assertEqual(self.product("TABLE-1")["on_hand"], 2)
        self.assertEqual(len(self.api.get("/api/counts?sku=TABLE-1").json()), 1)
        self.post("/api/companies", dict(name="Elsewhere"))
        self.assertEqual(self.api.get("/api/counts?sku=TABLE-1").json(), [])
        self.post("/api/counts", count("TABLE-1", 2, 3), 404)

    def test_competing_counts(self):
        self.post("/api/products", PART)

        def adjust(n):
            return self.api.post(
                "/api/counts", json=count("ND-1", 10, n, "SC-" + str(n))
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(adjust, [8, 9])), [201, 409])
        self.reconcile()

    def test_counted_lots_issued_and_reversed(self):
        self.post("/api/counts", count("WHL-05", 950, 0))
        self.assertEqual(self.capacity(), 0)
        self.post("/api/counts", count("WHL-05", 0, 50, "SC-2"), 409)
        self.post("/api/counts", count("WHL-05", 0, 50, "SC-2", 25000))
        self.assertEqual(self.capacity(), 10)
        self.post("/api/production", build(quantity=10))
        self.post("/api/counts", count("WHL-05", 50, 49, "SC-3"), 409)
        self.post("/api/production/MO-1/complete", {}, 200)
        self.assertEqual(self.product("WHL-05")["on_hand"], 0)
        lots = self.api.get("/api/finished-goods").json()["batches"][0]["lots"]
        counted = next(r for r in lots if r["sku"] == "WHL-05")
        self.assertEqual(
            (counted["value"], counted["receipt_id"]), (1250000, "Count SC-2")
        )
        self.reconcile()
        self.post("/api/production/MO-1/reverse", dict(reason="Incorrect build"), 200)
        self.assertEqual(self.product("WHL-05")["on_hand"], 50)
        self.reconcile()

    def test_costs_and_lot_limits(self):
        self.post("/api/products", PART)
        self.post("/api/counts", count("ND-1", 10, 13, cost=1500))
        self.post("/api/counts", count("ND-1", 13, 1, "SC-2"))
        self.assertEqual(self.reconcile()["adjustments"], 4500 - 12500 - 3000)
        row = self.api.get("/api/counts?sku=ND-1").json()[0]
        self.assertEqual(len(row["lots"]), 2)
        current = self.product("FIX-12")["on_hand"]
        self.post("/api/counts", count("FIX-12", current, 4, "SC-3"))
        self.post("/api/returns", goods(units=5), 409)
        self.reconcile()
