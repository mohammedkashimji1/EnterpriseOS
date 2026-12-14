import sqlite3
import unittest
from purchasing import connect, create_order, receive, received, record_invoice, match_invoice


class PurchasingTests(unittest.TestCase):
    def setUp(self):
        self.db = connect()
        self.addCleanup(self.db.close)
        create_order(self.db, "PO", "Demo Parts", "WHEEL", 1000, 50_000)

    def invoice(self, units=1000, price=50_000):
        record_invoice(self.db, "I", "PO", units, price)
        return match_invoice(self.db, "I")

    def test_no_delivery(self):
        self.assertEqual(self.invoice().status, "HOLD")

    def test_short_delivery_then_completion(self):
        receive(self.db, "R1", "PO", 950)
        result = self.invoice()
        self.assertEqual(result.status, "HOLD")
        self.assertEqual(result.difference_paise, 2_500_000)
        receive(self.db, "R2", "PO", 50)
        self.assertEqual(match_invoice(self.db, "I").status, "READY FOR REVIEW")

    def test_equal_totals_can_hide_wrong_price_and_quantity(self):
        receive(self.db, "R", "PO", 1000)
        result = self.invoice(500, 100_000)
        self.assertEqual(result.difference_paise, 0)
        self.assertEqual(result.status, "HOLD")

    def test_one_paisa_price_error(self):
        receive(self.db, "R", "PO", 1000)
        self.assertEqual(self.invoice(price=50_001).status, "HOLD")

    def test_duplicate_invoice(self):
        self.invoice()
        with self.assertRaises(sqlite3.IntegrityError):
            self.invoice()

    def test_duplicate_receipt(self):
        receive(self.db, "R", "PO", 100)
        with self.assertRaises(sqlite3.IntegrityError):
            receive(self.db, "R", "PO", 100)
        self.assertEqual(received(self.db, "PO"), 100)

    def test_over_delivery_leaves_quantity_unchanged(self):
        receive(self.db, "R1", "PO", 950)
        with self.assertRaises(ValueError):
            receive(self.db, "R2", "PO", 51)
        self.assertEqual(received(self.db, "PO"), 950)

    def test_invalid_quantities(self):
        for units in (0, -1, 1.5, True):
            with self.subTest(units=units), self.assertRaises(ValueError):
                receive(self.db, "R", "PO", units)
