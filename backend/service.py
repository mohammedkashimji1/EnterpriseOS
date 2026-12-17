"""All mutations take place in the caller's transaction."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import text


class Conflict(ValueError):
    pass


class Missing(LookupError):
    pass


IST = timezone(timedelta(hours=5, minutes=30))


def business_day(stamp=None):
    t = datetime.fromisoformat(stamp) if stamp else datetime.now(IST)
    return t.astimezone(IST).date()


def now():
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class Scope:
    conn: object
    org: str

    @property
    def dialect(self):
        return self.conn.dialect


def run(c: Scope, sql, **params):
    return c.conn.execute(text(sql), dict(params, org=c.org))


def rows(c, sql, **params):
    return [dict(r) for r in run(c, sql, **params).mappings()]


def create_order(c, order):
    run(
        c,
        "INSERT INTO org_suppliers VALUES (:org, :s) ON CONFLICT DO NOTHING",
        s=order.supplier,
    )
    run(
        c,
        "INSERT INTO org_orders VALUES (:org, :id, :s, :due, :stamp)",
        id=order.id,
        s=order.supplier,
        due=order.due.isoformat() if c.dialect.name == "sqlite" else order.due,
        stamp=now(),
    )
    for line in sorted(order.lines, key=lambda x: x.sku):
        run(
            c,
            """INSERT INTO org_catalog(org,sku,name,kind)
            VALUES(:org,:sku,:name,'Component') ON CONFLICT DO NOTHING""",
            sku=line.sku,
            name=line.name,
        )
        if (
            run(
                c,
                "SELECT kind FROM org_catalog WHERE org=:org AND sku=:sku",
                sku=line.sku,
            ).scalar_one()
            != "Component"
        ):
            raise Conflict("Choose a component SKU for this purchase.")
        run(
            c,
            "INSERT INTO org_products VALUES (:org, :sku, :name) ON CONFLICT DO NOTHING",
            sku=line.sku,
            name=line.name,
        )
        name = run(
            c, "SELECT name FROM org_products WHERE org=:org AND sku=:sku", sku=line.sku
        ).scalar_one()
        if name != line.name:
            raise Conflict(f"{line.sku} already belongs to {name}.")
        run(
            c,
            "INSERT INTO org_order_lines VALUES (:org, :oid, :sku, :units, :price)",
            oid=order.id,
            sku=line.sku,
            units=line.units,
            price=line.price,
        )


def lock_order(c, oid):
    sql = "SELECT id FROM org_orders WHERE org=:org AND id=:oid"
    if c.dialect.name == "postgresql":
        sql += " FOR UPDATE"
    if run(c, sql, oid=oid).scalar() is None:
        raise Missing("Purchase order not found.")


def add_document(c, oid, doc, invoice=False):
    lock_order(c, oid)
    order = orders(c, oid)[0]
    lines = {x["sku"]: x for x in order["lines"]}
    if invoice and set(lines) != {part.sku for part in doc.lines}:
        raise Conflict("The final invoice must cover every ordered SKU exactly once.")
    if invoice:
        run(
            c,
            "INSERT INTO org_invoices VALUES (:org, :id, :oid, :stamp)",
            id=doc.id,
            oid=oid,
            stamp=now(),
        )
    else:
        stamp = now()
        delivered = getattr(doc, "delivered_on", None) or business_day(stamp)
        if not business_day(order["created_at"]) <= delivered <= business_day(stamp):
            raise Conflict("Delivery must be between the order date and today (IST).")
        run(
            c,
            """INSERT INTO org_receipts(org,id,order_id,created_at,delivered_on)
                VALUES (:org,:id,:oid,:stamp,:delivered)""",
            id=doc.id,
            oid=oid,
            stamp=stamp,
            delivered=delivered
            if c.dialect.name == "postgresql"
            else delivered.isoformat(),
        )
    for part in doc.lines:
        if part.sku not in lines:
            raise Conflict(f"{part.sku} is not on this order.")
        line = lines[part.sku]
        data = dict(id=doc.id, oid=oid, **part.model_dump())
        if invoice:
            run(
                c,
                "INSERT INTO org_invoice_lines VALUES (:org, :id, :oid, :sku, :units, :price)",
                **data,
            )
        else:
            remaining = line["units"] - line["received"]
            if part.units > remaining:
                raise Conflict(f"Only {remaining} units of {part.sku} remain open.")
            run(
                c,
                "INSERT INTO org_receipt_lines VALUES (:org, :id, :oid, :sku, :units)",
                **data,
            )


def review(c, oid):
    lock_order(c, oid)
    record = orders(c, oid)[0]
    if record["status"] != "Ready":
        raise Conflict("Only a fully matched, unreviewed invoice can be approved.")
    run(
        c,
        "INSERT INTO org_reviews VALUES (:org, :id, :stamp, :amount)",
        id=record["invoice"],
        stamp=now(),
        amount=record["billed_value"],
    )


def create_bom(c, recipe):
    if c.dialect.name == "postgresql":
        run(c, "SELECT pg_advisory_xact_lock(7152027)")
    if run(
        c,
        "SELECT 1 FROM org_bom WHERE org=:org AND model=:model AND revision=:rev",
        model=recipe.model,
        rev=recipe.id,
    ).first():
        raise Conflict(
            "This revision exists. Give your new design a different revision."
        )
    for line in recipe.lines:
        if not run(
            c, "SELECT 1 FROM org_products WHERE org=:org AND sku=:s", s=line.sku
        ).first():
            raise Conflict(
                f"Unknown SKU {line.sku}. Add the component in Products first."
            )
        run(
            c,
            "INSERT INTO org_bom VALUES (:org, :model,:rev,:sku,:units)",
            model=recipe.model,
            rev=recipe.id,
            sku=line.sku,
            units=line.units,
        )


def reconcile(record):
    issues = []
    ordered = received = billed = 0
    for line in record["lines"]:
        ordered += line["units"] * line["price"]
        received += line["received"] * line["price"]
        if record["invoice"]:
            billed += line["billed"] * line["bill_price"]
            if line["billed"] != line["units"]:
                issues.append(
                    f"{line['sku']} · Invoice quantity differs from the order."
                )
            if line["received"] != line["billed"]:
                issues.append(
                    f"{line['sku']} · Billed {line['billed']}, received {line['received']}."
                )
            if line["price"] != line["bill_price"]:
                issues.append(
                    f"{line['sku']} · Invoice unit price differs from the order."
                )
    status = "Awaiting invoice"
    if record["invoice"]:
        status = "On hold" if issues else "Ready"
        if record["reviewed_at"]:
            status = "Approved"
    record.update(
        returned_value=sum(l["returned"] * l["price"] for l in record["lines"]),
        status=status,
        issues=issues,
        ordered_value=ordered,
        received_value=received,
        billed_value=billed,
        variance=billed - received if record["invoice"] else None,
    )


def orders(c, oid=None):
    where = " WHERE o.org=:org" + (" AND o.id=:oid" if oid else "")
    params = {"oid": oid} if oid else {}
    result = rows(
        c,
        """SELECT o.id,o.supplier,o.created_at,o.due, i.id AS invoice, i.created_at AS invoice_at,
                        v.created_at AS reviewed_at FROM org_orders o
                        LEFT JOIN org_invoices i ON i.org=o.org AND i.order_id=o.id
                        LEFT JOIN org_reviews v ON v.org=o.org AND v.invoice_id=i.id"""
        + where
        + " ORDER BY o.created_at DESC, o.id",
        **params,
    )
    index = {row["id"]: dict(row, lines=[], receipts=[]) for row in result}
    if oid and not result:
        raise Missing("Purchase order not found.")
    for item in rows(
        c,
        """SELECT o.id, l.sku,p.name,l.units,l.price,
                          COALESCE((SELECT SUM(t.units) FROM org_returns t
                              JOIN org_receipts b ON b.org=t.org AND b.id=t.receipt_id
                              WHERE b.org=o.org AND b.order_id=o.id AND t.sku=l.sku
                              AND t.voided_at IS NULL),0) AS returned,
                          COALESCE((SELECT SUM(r.units) FROM org_receipt_lines r
                              WHERE r.org=o.org AND r.order_id=o.id AND r.sku=l.sku),0) AS received,
                          i.units AS billed,i.price AS bill_price
                          FROM org_orders o JOIN org_order_lines l ON l.org=o.org AND o.id=l.order_id
                          JOIN org_products p ON p.org=o.org AND p.sku=l.sku
                          LEFT JOIN org_invoice_lines i ON i.org=o.org AND i.order_id=o.id AND i.sku=l.sku"""
        + where
        + " ORDER BY l.sku",
        **params,
    ):
        index[item.pop("id")]["lines"].append(item)
    for row in rows(
        c,
        """SELECT o.id AS oid,r.id,r.created_at,r.delivered_on,l.sku,l.units
                        FROM org_orders o JOIN org_receipts r ON r.org=o.org AND r.order_id=o.id
                        JOIN org_receipt_lines l ON l.org=o.org AND r.id=l.receipt_id"""
        + where
        + " ORDER BY r.created_at DESC, l.sku",
        **params,
    ):
        index[row.pop("oid")]["receipts"].append(row)
    for row in index.values():
        reconcile(row)
    return list(index.values())


def workspace(c):
    records = orders(c)
    stock = {}
    for record in records:
        for line in record["lines"]:
            sku = line["sku"]
            item = stock.setdefault(
                sku,
                dict(
                    sku=sku,
                    name=line["name"],
                    received=0,
                    returned=0,
                    inbound=0,
                    value=0,
                    price=line["price"],
                ),
            )
            item["received"] += line["received"]
            item["inbound"] += line["units"] - line["received"]
            item["returned"] += line["returned"]
            item["value"] += (line["received"] - line["returned"]) * line["price"]
    for part in rows(
        c,
        """SELECT p.sku,p.name,c.opening,c.opening_cost FROM org_products p
         JOIN org_catalog c ON c.org=p.org AND c.sku=p.sku
         WHERE p.org=:org ORDER BY p.sku""",
    ):
        sku = part["sku"]
        item = stock.setdefault(
            sku,
            dict(
                sku=sku,
                name=part["name"],
                received=0,
                returned=0,
                inbound=0,
                value=0,
                price=part["opening_cost"],
            ),
        )
        item["opening"] = part["opening"]
        item.update(value=0, adjustment=0)
    for item in stock.values():
        item.update(reserved=0, consumed=0)
    for line in rows(
        c,
        """SELECT r.sku,b.state,SUM(r.units) AS qty FROM org_requirements r
        JOIN org_builds b ON b.org=r.org AND b.id=r.job WHERE r.org=:org
        AND b.state IN ('Reserved','Completed') GROUP BY r.sku,b.state""",
    ):
        key = "reserved" if line["state"] == "Reserved" else "consumed"
        stock[line["sku"]][key] = int(line["qty"])
    for lot in rows(c, "SELECT sku,remaining,price FROM stock_lots WHERE org=:org"):
        stock[lot["sku"]]["value"] += int(lot["remaining"]) * lot["price"]
    for line in rows(
        c, "SELECT sku,SUM(delta) AS net FROM org_counts WHERE org=:org GROUP BY sku"
    ):
        if line["sku"] in stock:
            stock[line["sku"]]["adjustment"] = int(line["net"])
    for item in stock.values():
        item["on_hand"] = (
            item["opening"]
            + item["adjustment"]
            + item["received"]
            - item["consumed"]
            - item["returned"]
        )
        item["available"] = item["on_hand"] - item["reserved"]
    designs = {}
    for part in rows(
        c, "SELECT * FROM org_bom WHERE org=:org ORDER BY model, revision DESC, sku"
    ):
        key = part["model"], part["revision"]
        design = designs.setdefault(key, dict(model=key[0], revision=key[1], parts=[]))
        design["parts"].append(dict(sku=part["sku"], units=part["units"]))
    return {
        "orders": records,
        "stock": list(stock.values()),
        "designs": list(designs.values()),
        "database": c.dialect.name,
    }


def plan(c, model, revision, quantity):
    data = workspace(c)
    design = next(
        (
            d
            for d in data["designs"]
            if d["model"] == model and d["revision"] == revision
        ),
        None,
    )
    if not design:
        raise Missing("Design revision not found.")
    inventory = {p["sku"]: p for p in data["stock"]}
    parts = []
    for part in design["parts"]:
        item = inventory[part["sku"]]
        required = part["units"] * quantity
        gap = max(0, required - item["available"])
        parts.append(
            {
                **item,
                "per_unit": part["units"],
                "required": required,
                "short": gap,
                "to_buy": max(0, gap - item["inbound"]),
            }
        )
    capacity = min(p["available"] // p["per_unit"] for p in parts)
    return dict(capacity=capacity, feasible=min(capacity, quantity), parts=parts)
