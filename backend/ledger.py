"""A posted invoice and its optional reversal each encode one balanced pair."""

from .access import event
from .service import Conflict, lock_order, now, rows, run


def change(scope, user, order_id, reverse=False, note=""):
    lock_order(scope, order_id)
    approved = run(
        scope,
        """SELECT r.invoice_id,r.amount FROM org_reviews r
        JOIN org_invoices i ON i.org=r.org AND i.id=r.invoice_id
        WHERE r.org=:org AND i.order_id=:oid""",
        oid=order_id,
    ).first()
    if not approved:
        raise Conflict("Approve a matched invoice first.")
    invoice, amount = approved
    history = set(
        run(
            scope,
            "SELECT kind FROM journals WHERE org=:org AND invoice=:invoice",
            invoice=invoice,
        ).scalars()
    )
    if reverse and history != {"post"}:
        raise Conflict("Only an unreversed posting can be reversed.")
    if not reverse and history:
        raise Conflict("This invoice has already been posted.")
    run(
        scope,
        "INSERT INTO journals VALUES (:org,:invoice,:kind,:login,:stamp,:note,:amount)",
        invoice=invoice,
        kind="reverse" if reverse else "post",
        login=user["login"],
        stamp=now(),
        note=note,
        amount=amount,
    )
    event(scope, user, "Journal reversed" if reverse else "Journal posted", invoice)
    return {"invoice": invoice, "amount": amount}


def ledger(scope):
    entries = rows(
        scope,
        """SELECT j.invoice,i.order_id,o.supplier,j.kind,j.login,j.stamp,j.note,j.amount
        FROM journals j JOIN org_invoices i ON j.org=i.org AND j.invoice=i.id
        JOIN org_orders o ON o.org=i.org AND o.id=i.order_id WHERE j.org=:org
        ORDER BY j.stamp DESC""",
    )
    debit = credit = 0
    for e in entries:
        accounts = ["1200 · Inventory", "2100 · Accounts payable"]
        if e["kind"] == "reverse":
            accounts.reverse()
            credit += e["amount"]
        else:
            debit += e["amount"]
        e["debit"], e["credit"] = accounts
    return {"entries": entries, "net": debit - credit, "turnover": debit + credit}
