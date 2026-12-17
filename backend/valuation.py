"""Batch costs and material-to-journal reconciliation. All amounts are in paise."""

from .access import event
from .ledger import ledger
from .production import lock
from .service import Conflict, Missing, now, orders, rows, run


def save_costs(s, user, job, doc):
    lock(s)
    state = run(
        s, "SELECT state FROM org_builds WHERE org=:org AND id=:job", job=job
    ).scalar()
    if not state:
        raise Missing("Production order not found.")
    if state != "Completed":
        raise Conflict("Only a completed batch can be costed.")
    current = run(
        s,
        "SELECT COALESCE(MAX(version),0) FROM org_costs WHERE org=:org AND job=:job",
        job=job,
    ).scalar_one()
    if doc.version != current:
        raise Conflict(
            "Another cost sheet was saved. Refresh to see the latest version."
        )
    run(
        s,
        """INSERT INTO org_costs(org,job,version,labour,overhead,note,stamp,login)
        VALUES(:org,:job,:v,:labour,:overhead,:note,:stamp,:login)""",
        job=job,
        v=current + 1,
        labour=doc.labour,
        overhead=doc.overhead,
        note=doc.note,
        stamp=now(),
        login=user["login"],
    )
    event(s, user, "Batch costs saved", f"{job} / v{current + 1}")
    return {"job": job, "version": current + 1}


def register(s, finance):
    batches = rows(
        s,
        """SELECT id,model,revision,quantity,state,updated_at FROM org_builds
        WHERE org=:org AND state IN ('Completed','Reversed') ORDER BY updated_at DESC,id""",
    )
    active = [b for b in batches if b["state"] == "Completed"]
    data = {"units": sum(b["quantity"] for b in active), "batches": batches}
    if not finance:
        return data
    index = {b["id"]: b for b in batches}
    for b in batches:
        b.update(materials=0, lots=[], history=[])
    for row in rows(
        s,
        """SELECT i.job,i.receipt_id,i.sku,i.units,p.price,l.order_id
        FROM org_issues i JOIN org_receipt_lines l
          ON i.org=l.org AND i.sku=l.sku AND i.receipt_id=l.receipt_id
        JOIN org_order_lines p ON p.org=l.org AND p.order_id=l.order_id AND p.sku=l.sku
        WHERE i.org=:org ORDER BY i.sku,i.receipt_id""",
    ):
        batch = index[row.pop("job")]
        row["value"] = row["units"] * row["price"]
        batch["lots"].append(row)
        batch["materials"] += row["value"]
    for row in rows(
        s,
        """SELECT i.job,i.sku,i.units,c.opening_cost AS price
                FROM org_opening_issues i JOIN org_catalog c ON c.org=i.org AND c.sku=i.sku
                WHERE i.org=:org ORDER BY i.sku""",
    ):
        batch = index[row.pop("job")]
        row.update(
            receipt_id="Opening balance",
            order_id="—",
            value=row["units"] * row["price"],
        )
        batch["lots"].insert(0, row)
        batch["materials"] += row["value"]
    for row in rows(
        s,
        """SELECT i.job,i.sku,i.units,i.adjustment,c.unit_cost AS price
            FROM org_found_issues i JOIN org_counts c ON i.org=c.org AND i.adjustment=c.id
            WHERE i.org=:org ORDER BY c.stamp,c.id""",
    ):
        batch = index[row.pop("job")]
        row.update(
            receipt_id="Count " + row.pop("adjustment"),
            order_id="—",
            value=row["units"] * row["price"],
        )
        batch["lots"].append(row)
        batch["materials"] += row["value"]
    for row in rows(
        s,
        """SELECT job,version,labour,overhead,login,note,stamp FROM org_costs
        WHERE org=:org ORDER BY version DESC""",
    ):
        index[row.pop("job")]["history"].append(row)
    for b in batches:
        current = (
            b["history"][0] if b["history"] else dict(version=0, labour=0, overhead=0)
        )
        b.update({k: current[k] for k in ("version", "labour", "overhead")})
        b["total"] = b["materials"] + b["labour"] + b["overhead"]
        # Round half up only for display. Sum exact batch amounts.
        b["unit_cost"] = (2 * b["total"] + b["quantity"]) // (2 * b["quantity"])
    for k in ("materials", "labour", "overhead", "total"):
        data[k] = sum(b[k] for b in active)
    data["pending"] = sum(not b["history"] for b in active)
    return data


def reconciliation(s):
    records = orders(s)
    journal = ledger(s)
    lines = []
    by_order = {}
    for e in journal["entries"]:
        by_order.setdefault(e["order_id"], []).append(e)
    for order in records:
        entries = by_order.get(order["id"], [])
        gross = order["received_value"]
        returned = order["returned_value"]
        expected = gross - returned
        posted = sum(e["amount"] * e["sign"] for e in entries)
        credited = -sum(e["amount"] * e["sign"] for e in entries if e.get("credit_id"))
        pending = returned - credited
        issues = []
        if gross and not any(e["kind"] == "post" for e in entries):
            issues.append(
                {
                    "Ready": "Review invoice",
                    "Approved": "Post invoice",
                    "Awaiting invoice": "Awaiting invoice",
                    "On hold": "Resolve invoice hold",
                }[order["status"]]
            )
        if any(e["kind"] == "reverse" for e in entries):
            issues.append("Invoice reversed")
        if pending:
            issues.append("Awaiting supplier credit")
        if not gross and order["invoice"]:
            issues.append("Awaiting delivery")
        lines.append(
            dict(
                id=order["id"],
                supplier=order["supplier"],
                invoice=order["invoice"],
                received=gross,
                returned=returned,
                net=expected,
                posted=posted,
                gap=expected - posted,
                pending_credit=pending,
                issues=issues,
            )
        )
    # Check physical lots and completed material issues independently of PO totals.
    component_value = sum(
        int(r["remaining"]) * r["price"]
        for r in rows(s, "SELECT remaining,price FROM stock_lots WHERE org=:org")
    )
    opening = 0
    for lot in rows(
        s, "SELECT opening,remaining,price FROM opening_lots WHERE org=:org"
    ):
        opening += lot["opening"] * lot["price"]
    adjustments = int(
        run(
            s, "SELECT COALESCE(SUM(value_change),0) FROM org_counts WHERE org=:org"
        ).scalar_one()
    )
    goods = register(s, True)
    net = sum(r["net"] for r in lines)
    return dict(
        lines=sorted(lines, key=lambda r: (not r["issues"], -abs(r["gap"]), r["id"])),
        components=component_value,
        materials=goods["materials"],
        conversion=goods["labour"] + goods["overhead"],
        opening=opening,
        adjustments=adjustments,
        physical_gap=opening + adjustments + net - component_value - goods["materials"],
        expected=net,
        posted=journal["net"],
        gap=net - journal["net"],
        unmatched=sum(bool(r["issues"] or r["gap"]) for r in lines),
        absolute_gap=sum(abs(r["gap"]) for r in lines),
        pending_credit=sum(r["pending_credit"] for r in lines),
    )
