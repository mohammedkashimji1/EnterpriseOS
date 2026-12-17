"""One physical return per receipt line and one active supplier credit per return."""

from .access import event
from .production import lock
from .service import Conflict, Missing, lock_order, now, rows, run

LOTS = """SELECT b.receipt_id,b.order_id,b.sku,b.price,b.remaining,o.supplier,
    COALESCE((SELECT SUM(q.units) FROM org_requirements q JOIN org_builds j
       ON j.org=q.org AND j.id=q.job WHERE q.org=b.org AND q.sku=b.sku AND j.state='Reserved'),0) AS reserved,
    SUM(b.remaining) OVER(PARTITION BY b.sku) + COALESCE((SELECT l.remaining FROM opening_lots l
        WHERE l.org=b.org AND l.sku=b.sku),0) AS on_hand
    FROM lot_balances b JOIN org_orders o ON o.org=b.org AND o.id=b.order_id
    WHERE b.org=:org"""


def lots(s, sku=None):
    query = (
        LOTS + (" AND b.sku=:sku" if sku else "") + " ORDER BY b.receipt_id DESC,b.sku"
    )
    data = rows(s, query, sku=sku)
    for l in data:
        l["remaining"] = int(l["remaining"])
        available = int(l.pop("on_hand")) - int(l.pop("reserved"))
        l["limit"] = max(0, min(available, l["remaining"]))
    return data


def returns(s, finance):
    candidates = lots(s)
    items = rows(
        s,
        """SELECT t.id,t.receipt_id,t.sku,t.units,t.reason,t.login,t.stamp,
           t.voided_at,t.voided_by,t.void_reason,l.order_id,l.price,o.supplier
        FROM org_returns t JOIN lot_balances l
          ON l.org=t.org AND l.receipt_id=t.receipt_id AND l.sku=t.sku
        JOIN org_orders o ON o.org=t.org AND o.id=l.order_id
        WHERE t.org=:org ORDER BY t.stamp DESC,t.id""",
    )
    if not finance:
        for item in candidates + items:
            item.pop("price")
    else:
        posted = {
            e["order_id"]: e["invoice"]
            for e in rows(
                s,
                """SELECT i.order_id,j.invoice FROM journals j JOIN org_invoices i ON i.org=j.org AND i.id=j.invoice
               WHERE j.org=:org AND j.kind='post' AND NOT EXISTS (SELECT 1 FROM journals rev
                 WHERE rev.org=j.org AND rev.invoice=j.invoice AND rev.kind='reverse')""",
            )
        }
        history = {}
        for c in rows(
            s,
            """SELECT id,return_id,amount,invoice,stamp,login,reversed_at,reversed_by,reason
                         FROM org_credits WHERE org=:org ORDER BY stamp DESC,id""",
        ):
            history.setdefault(c.pop("return_id"), []).append(c)
        for t in items:
            t["history"] = history.get(t["id"], [])
            t["credit"] = next(
                (c["id"] for c in t["history"] if not c["reversed_at"]), None
            )
            t["invoice"] = posted.get(t["order_id"])
            t["amount"] = t["units"] * t["price"]
    return {"lots": candidates, "items": items}


def record(s, user, doc):
    lock(s)
    lot = next((l for l in lots(s, doc.sku) if l["receipt_id"] == doc.receipt_id), None)
    if lot is None:
        raise Missing("Receipt line not found.")
    if doc.units > lot["limit"]:
        raise Conflict(
            f"Only {lot['limit']} unreserved units can be returned from this receipt."
        )
    run(
        s,
        """INSERT INTO org_returns(org,id,receipt_id,sku,units,reason,login,stamp)
        VALUES(:org,:id,:receipt_id,:sku,:units,:reason,:login,:stamp)""",
        login=user["login"],
        stamp=now(),
        **doc.model_dump(),
    )
    event(s, user, "Goods returned", doc.id + " / " + doc.receipt_id)
    return {"id": doc.id}


def active(s, rid):
    lock(s)
    t = (
        run(
            s,
            """SELECT t.id,t.voided_at,t.units,b.price,b.order_id
            FROM org_returns t JOIN lot_balances b ON b.org=t.org AND b.receipt_id=t.receipt_id AND b.sku=t.sku
            WHERE t.org=:org AND t.id=:rid""",
            rid=rid,
        )
        .mappings()
        .first()
    )
    if t is None:
        raise Missing("Return not found.")
    if t["voided_at"]:
        raise Conflict("This return has already been voided.")
    lock_order(s, t["order_id"])
    credit = run(
        s,
        "SELECT id FROM org_credits WHERE org=:org AND return_id=:rid AND reversed_at IS NULL",
        rid=rid,
    ).scalar()
    return t, credit


def void(s, user, rid, doc):
    _, credit = active(s, rid)
    if credit:
        raise Conflict("Reverse the active supplier credit before voiding this return.")
    run(
        s,
        """UPDATE org_returns SET voided_at=:ts,voided_by=:login,void_reason=:note
        WHERE org=:org AND id=:rid""",
        ts=now(),
        login=user["login"],
        note=doc.reason,
        rid=rid,
    )
    event(s, user, "Return voided", rid)
    return {"id": rid}


def post_credit(s, user, rid, doc):
    t, credit = active(s, rid)
    if credit:
        raise Conflict("A credit is already posted against this return.")
    invoice = run(
        s,
        """SELECT i.id FROM org_invoices i JOIN journals j ON j.org=i.org AND j.invoice=i.id
        WHERE i.org=:org AND i.order_id=:oid AND j.kind='post' AND NOT EXISTS (
        SELECT 1 FROM journals rev WHERE rev.org=i.org AND rev.invoice=i.id AND rev.kind='reverse')""",
        oid=t["order_id"],
    ).scalar()
    if not invoice:
        raise Conflict(
            "Post the original approved invoice before recording its credit."
        )
    if doc.amount != t["units"] * t["price"]:
        raise Conflict(
            "Credit must match the full return value at the original purchase price."
        )
    run(
        s,
        """INSERT INTO org_credits(org,id,return_id,invoice,amount,login,stamp)
        VALUES(:org,:id,:rid,:invoice,:amount,:login,:stamp)""",
        rid=rid,
        invoice=invoice,
        login=user["login"],
        stamp=now(),
        **doc.model_dump(),
    )
    event(s, user, "Supplier credit posted", doc.id + " / " + rid)
    return {"id": doc.id}


def reverse_credit(s, user, rid, doc):
    _, credit = active(s, rid)
    if credit != doc.credit:
        raise Conflict("The selected credit is no longer active. Refresh the register.")
    run(
        s,
        """UPDATE org_credits SET reversed_at=:ts,reversed_by=:login,reason=:note
        WHERE org=:org AND id=:id""",
        ts=now(),
        login=user["login"],
        note=doc.reason,
        id=credit,
    )
    event(s, user, "Supplier credit reversed", credit + " / " + rid)
    return {"id": credit}
