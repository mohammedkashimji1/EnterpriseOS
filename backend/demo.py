"""Fictional data for the local development workspace."""

from datetime import timedelta

from .contracts import Document, Invoice, Order, Recipe
from .service import add_document, business_day, create_bom, create_order, review, run


def seed(c):
    if c.dialect.name == "postgresql":
        run(c, "SELECT pg_advisory_xact_lock(7152028)")
    if run(c, "SELECT 1 FROM org_orders WHERE org=:org LIMIT 1").first():
        return
    examples = [
        (
            "PO-1036",
            "Tern Packaging",
            6,
            "BOX-01",
            "Shipping carton",
            200,
            8500,
            0,
            None,
        ),
        (
            "PO-1037",
            "Sora Hardware",
            -2,
            "FIX-12",
            "Fastener kit",
            200,
            12500,
            200,
            12500,
        ),
        (
            "PO-1038",
            "Arc Textiles",
            2,
            "PAD-12",
            "Linen seat pad",
            200,
            73000,
            200,
            75500,
        ),
        ("PO-1039", "Mira Precision", 3, "LFT-01", "Seat lift", 200, 85000, 120, None),
        (
            "PO-1040",
            "Northline Steel",
            0,
            "FRM-04",
            "Steel chair frame",
            200,
            125000,
            200,
            125000,
        ),
        (
            "PO-1041",
            "Orbit Components",
            -1,
            "WHL-05",
            "Swivel caster",
            1000,
            50000,
            950,
            50000,
        ),
    ]
    for oid, supplier, days, sku, name, units, price, delivered, billed in examples:
        due = business_day() + timedelta(days=days)
        create_order(
            c,
            Order(
                id=oid,
                supplier=supplier,
                due=due,
                lines=[dict(sku=sku, name=name, units=units, price=price)],
            ),
        )
        if delivered:
            add_document(
                c,
                oid,
                Document(id="GRN-" + oid[3:], lines=[dict(sku=sku, units=delivered)]),
            )
        if billed:
            doc = Invoice(
                id="INV-" + oid[3:], lines=[dict(sku=sku, units=units, price=billed)]
            )
            add_document(c, oid, doc, invoice=True)
    review(c, "PO-1037")
    create_bom(
        c,
        Recipe(
            model="Aero task chair",
            id="A",
            lines=[
                dict(sku="WHL-05", units=5),
                dict(sku="FRM-04", units=1),
                dict(sku="FIX-12", units=1),
                dict(sku="PAD-12", units=1),
            ],
        ),
    )
