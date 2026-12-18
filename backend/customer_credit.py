"""Customer returns and invoice credits. Quantities and taxes come from saved records."""

import json

from pydantic import Field

from . import access
from .contracts import Code, Model
from .production import lock
from .service import Conflict, Missing, business_day, rows, run

AMOUNTS = ("revenue", "cost", "cgst", "local_tax", "igst", "total")


class Credit(Model):
    movement: Code
    expected_total: int = Field(strict=True, gt=0)


def totals(lines):
    return {key: sum(line[key] for line in lines) for key in AMOUNTS}


def series(s, table, prefix):
    today = business_day()
    year = today.year - int(today.month < 4)
    start = f"{prefix}-{year}-"
    # Only internal callers supply the table identifier.
    seq = (
        run(
            s,
            f"SELECT COUNT(*) FROM {table} WHERE org=:org AND id LIKE :prefix",
            prefix=start + "%",
        ).scalar_one()
        + 1
    )
    if seq > 9999999:
        raise Conflict("The document series is full.")
    return start + f"{seq:07d}", today.isoformat()


def normalise(b):
    d = json.loads(b["details"])
    if "lines" not in d:
        # Legacy invoices stored one item directly in details.
        line = {
            k: d[k] for k in ("sku", "name", "unit", "price", "units", "hsn", "rate")
        }
        line.update({k: b[k] for k in AMOUNTS})
        d["lines"] = [line]
    b.update(
        details=d, credits=[], pending=[], refunds=[], payments=[], balance=b["total"]
    )


def preview(b, record, credited):
    original = {line["sku"]: line for line in b["details"]["lines"]}
    lines = []
    for item in record["items"]:
        line = original[item["sku"]]
        before = credited.get(item["sku"], 0)
        after = before + item["units"]
        n = line["units"]
        if after > n:
            raise Conflict("This return exceeds the original invoiced quantity.")

        def portion(key):
            # Round the cumulative share, then subtract the share already issued.
            return (line[key] * after + n // 2) // n - (
                line[key] * before + n // 2
            ) // n

        part = {**line, "units": item["units"]}
        for key in AMOUNTS[:-1]:
            part[key] = portion(key)
        # Damaged stock never re-enters inventory. Leave its expense in cost of sales.
        if record["decision"] == "Damaged":
            part["cost"] = 0
        part["total"] = (
            part["revenue"] + part["cgst"] + part["local_tax"] + part["igst"]
        )
        lines.append(part)
    return dict(
        movement=record["id"], decision=record["decision"], reason=record["reason"], lines=lines, **totals(lines)
    )


def apply(s, index):
    credited = {k: {} for k in index}
    for c in rows(
        s,
        """SELECT id,bill,movement,dated,details,revenue,cost,cgst,local_tax,igst,total,creator
            FROM org_customer_credits WHERE org=:org ORDER BY dated DESC,id DESC""",
    ):
        c.update(json.loads(c.pop("details")))
        b = index[c["bill"]]
        b["credits"].append(c)
        b["balance"] -= c["total"]
        counts = credited[c["bill"]]
        for line in c["lines"]:
            counts[line["sku"]] = counts.get(line["sku"], 0) + line["units"]
    for refund in rows(
        s, "SELECT * FROM org_refunds WHERE org=:org ORDER BY dated DESC,id"
    ):
        b = index[refund["bill"]]
        b["refunds"].append(refund)
        b["balance"] += refund["amount"]
    waiting = {}
    for row in rows(
        s,
        """SELECT m.id,m.reason,b.id AS bill,l.sku,l.units,
          COALESCE(x.decision,'Restocked') AS decision FROM org_movements m
        JOIN org_movement_lines l ON m.org=l.org AND m.id=l.movement
        LEFT JOIN org_return_checks x ON x.org=m.org AND x.movement=m.id
        JOIN org_bills b ON m.org=b.org AND m.sale=b.sale AND (b.dispatch IS NULL OR b.dispatch=x.dispatch)
        LEFT JOIN org_customer_credits c ON c.org=m.org AND c.movement=m.id
        WHERE m.org=:org AND m.kind='Return' AND c.id IS NULL
          AND COALESCE(x.decision,'Restocked')<>'Pending' ORDER BY m.stamp,m.id,l.sku""",
    ):
        r = waiting.setdefault(
            row["id"],
            dict(id=row["id"], decision=row["decision"], reason=row["reason"], bill=row["bill"], items=[]),
        )
        r["items"].append(row)
    for r in waiting.values():
        b = index[r["bill"]]
        b["pending"].append(preview(b, r, credited[b["id"]]))


def issue(s, user, bill_id, doc, load):
    lock(s)
    b = next((b for b in load(s) if b["id"] == bill_id), None)
    if not b:
        raise Missing("Invoice not found.")
    match = next((c for c in b["pending"] if c["movement"] == doc.movement), None)
    if not match or match["total"] != doc.expected_total:
        raise Conflict(
            "Return already credited or amounts changed. Refresh the invoice."
        )
    ref, day = series(s, "org_customer_credits", "CN")
    details = json.dumps({"reason": match["reason"], "lines": match["lines"], "decision": match["decision"]})
    run(
        s,
        """INSERT INTO org_customer_credits VALUES(:org,:id,:bill,:movement,:dated,:details,
              :revenue,:cost,:cgst,:local_tax,:igst,:total,:creator)""",
        id=ref,
        bill=bill_id,
        dated=day,
        movement=doc.movement,
        details=details,
        creator=user["login"],
        **{k: match[k] for k in AMOUNTS},
    )
    access.event(
        s, user, "Customer credit issued", ref + " / " + bill_id + " / " + doc.movement
    )
    return dict(id=ref, total=match["total"])


def balance(s, bill):
    value = run(
        s,
        """SELECT b.total
        -COALESCE((SELECT SUM(c.total) FROM org_customer_credits c WHERE c.org=b.org AND c.bill=b.id),0)
        +COALESCE((SELECT SUM(f.amount) FROM org_refunds f WHERE f.org=b.org AND f.bill=b.id),0)
        -COALESCE((SELECT SUM(p.amount) FROM org_payments p
          WHERE p.org=b.org AND p.bill=b.id AND NOT EXISTS
          (SELECT 1 FROM org_payment_reversals r WHERE r.org=p.org AND r.payment=p.id)),0)
        FROM org_bills b WHERE b.org=:org AND b.id=:id""",
        id=bill,
    ).scalar()
    if value is None:
        raise Missing("Invoice not found.")
    return int(value)


def refund(s, user, doc):
    lock(s)
    current = balance(s, doc.bill)
    if not 0 < doc.amount <= -current:
        raise Conflict("Refund must be positive and cannot exceed the customer credit.")
    run(
        s,
        "INSERT INTO org_refunds VALUES(:org,:id,:bill,:dated,:amount,:method,:creator)",
        **doc.model_dump(),
        dated=business_day().isoformat(),
        creator=user["login"],
    )
    access.event(s, user, "Customer refund recorded", doc.bill + " / " + doc.id)
    return {"balance": current + doc.amount}
