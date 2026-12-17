"""Append-only physical stock counts and lot allocations."""

from fastapi import Request
from pydantic import Field

from . import access, catalog, production, service
from .contracts import Code, Model, Name
from .service import Conflict, Missing, now, rows, run


class Count(Model):
    id: Code
    sku: Code
    previous: int = Field(strict=True, ge=0, le=9_007_199_254_740_991)
    counted: int = Field(strict=True, ge=0, le=9_007_199_254_740_991)
    reason: Name
    unit_cost: catalog.Amount = 0


def record(s, user, doc):
    production.lock(s)
    kind = run(
        s, "SELECT kind FROM org_catalog WHERE org=:org AND sku=:sku", sku=doc.sku
    ).scalar()
    if not kind:
        raise Missing("Product not found.")
    component = kind == "Component"
    if component:
        item = next(p for p in service.workspace(s)["stock"] if p["sku"] == doc.sku)
    else:
        item = catalog.finished(s, doc.sku)[0]
    if doc.previous != item["on_hand"]:
        raise Conflict("Stock changed. Refresh the product and count again.")
    delta = doc.counted - item["on_hand"]
    if not 0 < abs(delta) <= 1_000_000:
        raise Conflict("Record a difference between 1 and 1,000,000 units.")
    if item["available"] + delta < 0:
        raise Conflict("The count is below reserved stock. Resolve reservations first.")
    if bool(doc.unit_cost) != (component and delta > 0):
        raise Conflict("Enter a unit cost only for additional components.")
    if "\x00" in doc.reason:
        raise Conflict("Check the reason for this count.")
    lost = (
        list(production.allocate(s, doc.sku, -delta)) if component and delta < 0 else []
    )
    value = delta * doc.unit_cost - sum(q * price for _, _, q, price in lost)
    run(
        s,
        """INSERT INTO org_counts VALUES(:org,:id,:sku,:previous,:counted,
             :delta,:unit_cost,:value,:reason,:login,:stamp)""",
        **doc.model_dump(),
        delta=delta,
        value=value,
        login=user["login"],
        stamp=now(),
    )
    for origin, lot, units, price in lost:
        run(
            s,
            "INSERT INTO org_count_losses VALUES(:org,:id,:sku,:origin,:lot,:qty,:price)",
            id=doc.id,
            sku=doc.sku,
            origin=origin,
            lot=lot,
            qty=units,
            price=price,
        )
    access.event(s, user, "Stock corrected", f"{doc.id} / {doc.sku} / {delta:+d}")
    return {"id": doc.id, "delta": delta, "value_change": value}


def install(api):
    @api.post("/api/counts", status_code=201, tags=["Catalogue"])
    def count(doc: Count, request: Request):
        with access.authorized(request, "catalog", True) as (s, u):
            return record(s, u, doc)

    @api.get("/api/counts", tags=["Catalogue"])
    def history(sku: Code, request: Request):
        with access.authorized(request, "catalog") as (s, _):
            entries = rows(
                s,
                """SELECT id,sku,previous_qty,counted,delta,reason,
                         value_change,unit_cost,creator,stamp FROM org_counts
                         WHERE org=:org AND sku=:sku ORDER BY stamp DESC,id DESC""",
                sku=sku,
            )
            index = {entry["id"]: entry for entry in entries}
            for entry in entries:
                entry["lots"] = []
            for lot in rows(
                s,
                """SELECT adjustment,origin,lot,units,price FROM org_count_losses
                                  WHERE org=:org AND sku=:sku ORDER BY origin,lot""",
                sku=sku,
            ):
                index[lot.pop("adjustment")]["lots"].append(lot)
            return entries
