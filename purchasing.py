"""EnterpriseOS lesson 1. One item per order, one final invoice, multiple deliveries."""
import sqlite3
from dataclasses import dataclass


def connect(path=":memory:"):
    db = sqlite3.connect(path, isolation_level="DEFERRED")
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS orders (
            id TEXT PRIMARY KEY, supplier TEXT NOT NULL, sku TEXT NOT NULL,
            units INTEGER NOT NULL CHECK(units > 0),
            price_paise INTEGER NOT NULL CHECK(price_paise > 0)
        );
        CREATE TABLE IF NOT EXISTS receipts (
            id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id),
            units INTEGER NOT NULL CHECK(units > 0)
        );
        CREATE TABLE IF NOT EXISTS invoices (
            id TEXT PRIMARY KEY, order_id TEXT UNIQUE NOT NULL REFERENCES orders(id),
            units INTEGER NOT NULL CHECK(units > 0),
            price_paise INTEGER NOT NULL CHECK(price_paise > 0)
        );
    """)
    return db


def positive(*values):
    if any(type(value) is not int or value < 1 for value in values):
        raise ValueError("Enter positive whole units and a positive price in paise.")


def create_order(db, order_id, supplier, sku, units, price_paise):
    positive(units, price_paise)
    with db:
        db.execute("INSERT INTO orders VALUES (?, ?, ?, ?, ?)",
                   (order_id, supplier, sku, units, price_paise))


def received(db, order_id):
    return db.execute("SELECT COALESCE(SUM(units), 0) FROM receipts WHERE order_id = ?",
                      (order_id,)).fetchone()[0]


def receive(db, receipt_id, order_id, units):
    positive(units)
    with db:
        db.execute("BEGIN IMMEDIATE")
        order = db.execute("SELECT units FROM orders WHERE id = ?", (order_id,)).fetchone()
        if order is None:
            raise ValueError("Unknown purchase order.")
        if received(db, order_id) + units > order[0]:
            raise ValueError("Delivery exceeds the remaining quantity.")
        db.execute("INSERT INTO receipts VALUES (?, ?, ?)", (receipt_id, order_id, units))


def record_invoice(db, invoice_id, order_id, units, price_paise):
    positive(units, price_paise)
    with db:
        db.execute("INSERT INTO invoices VALUES (?, ?, ?, ?)",
                   (invoice_id, order_id, units, price_paise))


@dataclass(frozen=True)
class Match:
    ordered: int
    delivered: int
    billed: int
    invoice_paise: int
    received_value_paise: int
    issues: tuple[str, ...]

    @property
    def status(self):
        return "HOLD" if self.issues else "READY FOR REVIEW"

    @property
    def difference_paise(self):
        return self.invoice_paise - self.received_value_paise


def match_invoice(db, invoice_id):
    """Check quantities and price separately. Equal totals can hide different errors."""
    row = db.execute("""
        SELECT o.units, o.price_paise, i.units, i.price_paise,
               COALESCE(SUM(r.units), 0)
        FROM invoices i JOIN orders o ON o.id = i.order_id
        LEFT JOIN receipts r ON r.order_id = o.id
        WHERE i.id = ? GROUP BY i.id
    """, (invoice_id,)).fetchone()
    if row is None:
        raise ValueError("Unknown invoice.")
    ordered, agreed_price, billed, billed_price, delivered = row
    issues = []
    if billed != ordered:
        issues.append("Final invoice quantity differs from the order.")
    if billed != delivered:
        issues.append("Invoice quantity differs from the goods received.")
    if agreed_price != billed_price:
        issues.append("Invoice price differs from the agreed price.")
    return Match(ordered, delivered, billed, billed * billed_price,
                 delivered * agreed_price, tuple(issues))
