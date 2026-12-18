"""Atomic orders and auditable outbound and inbound movements of finished products."""

from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import Field, model_validator

from . import access, production
from .contracts import Code, Model, Name, Part, Priced, Quantity
from .service import Conflict, Missing, now, rows, run


class Sale(Model):
    id: Code
    customer: Name
    lines: list[Priced] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def distinct(self):
        if len({line.sku for line in self.lines}) != len(self.lines):
            raise ValueError("Combine repeated products into a single line.")
        return self


class Movement(Model):
    id: Code
    lines: list[Part] = Field(min_length=1, max_length=20)
    expected_moves: int | None = Field(default=None, strict=True, ge=0)

    @model_validator(mode="after")
    def distinct(self):
        if len({line.sku for line in self.lines}) != len(self.lines):
            raise ValueError("Enter each product once.")
        return self


class CustomerReturn(Movement):
    reason: Name
    dispatch: Name | None = None
    inspect: bool = Field(default=False, strict=True)


class Decision(Model):
    decision: Literal["Restocked", "Damaged"]
    note: Name


def inspect_return(s, user, sid, movement, doc):
    production.lock(s)
    if "\x00" in doc.note:
        raise Conflict("Check the inspection note.")
    result = run(
        s,
        """UPDATE org_return_checks SET decision=:decision, note=:note,
           inspector=:creator, stamp=:stamp
           WHERE org=:org AND movement=:movement AND sale=:sid AND decision='Pending'""",
        **doc.model_dump(), movement=movement, sid=sid, creator=user["login"], stamp=now(),
    )
    if result.rowcount != 1:
        raise Conflict("Choose a return still awaiting inspection. Refresh the order.")
    access.event(s, user, "Return inspected · " + doc.decision, sid + " / " + movement)
    return {"decision": doc.decision}


class DamageAction(Part):
    id: Code
    company: Name
    outcome: Literal["Repaired", "Disposed"]
    expected_remaining: Quantity
    note: Name


def resolve_damage(s, user, sid, movement, doc):
    if doc.company != user["org"]:
        raise Conflict("The active company changed. Refresh before recording an outcome.")
    production.lock(s)
    if "\x00" in doc.note:
        raise Conflict("Check the outcome note.")
    remaining = run(
        s,
        """SELECT i.units-COALESCE((
               SELECT SUM(a.units) FROM org_damage_actions a
               WHERE a.org=i.org AND a.movement=i.movement AND a.sku=i.sku),0)
           FROM org_return_checks c JOIN org_movement_lines i
             ON i.org=c.org AND i.movement=c.movement
           WHERE c.org=:org AND c.movement=:movement AND c.sale=:sid
             AND c.decision='Damaged' AND i.sku=:sku""",
        movement=movement, sid=sid, sku=doc.sku,
    ).scalar_one_or_none()
    if remaining is None or remaining != doc.expected_remaining:
        raise Conflict("This damaged return changed. Refresh and check the remaining units.")
    if doc.units > remaining:
        raise Conflict(f"Only {remaining} damaged units of {doc.sku} remain.")
    run(
        s,
        """INSERT INTO org_damage_actions(org,id,movement,sku,outcome,units,note,creator,stamp)
           VALUES(:org,:id,:movement,:sku,:outcome,:units,:note,:creator,:stamp)""",
        **doc.model_dump(exclude={"expected_remaining", "company"}),
        movement=movement, creator=user["login"], stamp=now(),
    )
    access.event(s, user, "Damage · " + doc.outcome, movement + " / " + doc.id)
    return {"id": doc.id, "remaining": remaining - doc.units}


def return_source(s, sid, doc):
    if "\x00" in doc.reason or "\x00" in (doc.dispatch or ""):
        raise Conflict("Check the return details.")
    dispatches = rows(
        s, """SELECT id FROM org_movements
              WHERE org=:org AND sale=:sale AND kind='Dispatch'""", sale=sid,
    )
    if not dispatches:
        raise Conflict("This order has no shipments.")
    source = doc.dispatch
    if source is None and len(dispatches) == 1:
        source = dispatches[0]["id"]
    if not source:
        # Orders with an older, unallocated return must stay on whole-order billing.
        if run(s, """SELECT 1 FROM org_movements m LEFT JOIN org_return_checks c
                     ON m.org=c.org AND m.id=c.movement WHERE m.org=:org AND m.sale=:sale
                     AND m.kind='Return' AND c.dispatch IS NULL""", sale=sid).first():
            return None
        raise Conflict("Choose the dispatch being returned.")
    available = {
        r["sku"]: r["remaining"] for r in rows(
            s, """SELECT d.sku,d.units-COALESCE((
                     SELECT SUM(i.units) FROM org_return_checks c JOIN org_movement_lines i
                     ON i.org=c.org AND i.movement=c.movement
                     WHERE c.org=d.org AND c.dispatch=d.movement AND i.sku=d.sku),0) AS remaining
                  FROM org_movement_lines d JOIN org_movements m
                  ON m.org=d.org AND m.id=d.movement
                  WHERE d.org=:org AND d.sale=:sale AND d.movement=:source AND m.kind='Dispatch'""",
            sale=sid, source=source,
        )
    }
    if any(line.units > available.get(line.sku, 0) for line in doc.lines):
        raise Conflict("Returned units exceed the remaining quantity on this dispatch.")
    return source


def orders(s, user, prices):
    own = user["role"] == "sales"
    condition = " AND s.creator=:login" if own else ""
    data = rows(
        s,
        """SELECT s.id,s.customer,s.state,s.creator,s.created_at,s.updated_at,
        s.updated_by,s.note, EXISTS(SELECT 1 FROM org_bills b WHERE b.org=s.org AND b.sale=s.id) AS invoiced
        FROM org_sales s WHERE s.org=:org"""
        + condition
        + " ORDER BY s.updated_at DESC,s.id",
        login=user["login"],
    )
    by_id = {o["id"]: o for o in data}
    for o in data:
        o.update(lines=[], moves=[])
    fields = "s.sale,s.sku,s.units,s.sent,s.returned,s.restocked" + (",s.price" if prices else "")
    for line in rows(
        s,
        "SELECT "
        + fields
        + " FROM sale_progress s WHERE s.org=:org"
        + condition
        + " ORDER BY s.sale,s.position",
        login=user["login"],
    ):
        parent = by_id[line.pop("sale")]
        line["remaining"] = (
            0 if parent["state"] == "Cancelled" else line["units"] - line["sent"]
        )
        parent["lines"].append(line)
    movements = {}
    for row in rows(
        s,
        """SELECT m.id,m.sale,m.kind,m.stamp,m.creator,m.reason,i.sku,i.units,
          c.dispatch,c.decision,c.note AS inspection_note,c.inspector,c.stamp AS inspected_at,
          EXISTS(SELECT 1 FROM org_bills b WHERE b.org=m.org AND b.sale=m.sale
                 AND (b.dispatch=m.id OR b.dispatch IS NULL)) AS billed
        FROM org_movements m JOIN org_movement_lines i ON m.org=i.org AND m.id=i.movement
        LEFT JOIN org_return_checks c ON c.org=m.org AND c.movement=m.id
        JOIN org_sales s ON s.org=m.org AND s.id=m.sale WHERE m.org=:org"""
        + condition
        + " ORDER BY m.stamp DESC,m.id,i.sku",
        login=user["login"],
    ):
        movement_id = row["id"]
        line = dict(sku=row.pop("sku"), units=row.pop("units"))
        if movement_id not in movements:
            parent = by_id[row.pop("sale")]
            row["lines"] = []
            movements[movement_id] = row
            parent["moves"].append(row)
        movements[movement_id]["lines"].append(line)
    if {"dispatch", "finance"} & access.ACCESS[user["role"]]:
        damaged = {}
        for m in movements.values():
            if m["decision"] == "Damaged":
                m["actions"] = []
                for line in m["lines"]:
                    line["unresolved"] = line["units"]
                    damaged[m["id"], line["sku"]] = line
        if damaged:
            for action in rows(
                s, """SELECT id,movement,sku,units,outcome,creator,stamp,note
                      FROM org_damage_actions WHERE org=:org ORDER BY stamp,id""",
            ):
                mid = action.pop("movement")
                movements[mid]["actions"].append(action)
                damaged[mid, action["sku"]]["unresolved"] -= action["units"]
    for o in data:
        if o["state"] == "Booked" and o["moves"]:
            o["state"] = "Partial"
        # Preserve the v0.7 shape for clients reading single-product orders.
        if len(o["lines"]) == 1:
            for field in ("sku", "units", "price"):
                if field in o["lines"][0]:
                    o[field] = o["lines"][0][field]
    return data


def book(s, user, doc, inventory):
    if "\x00" in doc.customer:
        raise Conflict("Check customer name.")
    products = {p["sku"]: p for p in inventory}
    for line in doc.lines:
        item = products.get(line.sku)
        if not item:
            raise Missing("Choose a finished product.")
        if line.price != item["price"]:
            raise Conflict(f"{line.sku} price changed. Refresh before booking.")
        if line.units > item["available"]:
            raise Conflict(
                f"Only {item['available']} units of {line.sku} are available."
            )
    stamp = now()
    # The existing header retains first-line fields to preserve old foreign keys.
    run(
        s,
        """INSERT INTO org_sales(org,id,customer,sku,units,price,state,creator,created_at,updated_by,updated_at)
        VALUES(:org,:id,:customer,:sku,:units,:price,'Booked',:login,:stamp,:login,:stamp)""",
        id=doc.id,
        customer=doc.customer,
        login=user["login"],
        stamp=stamp,
        **doc.lines[0].model_dump(),
    )
    for pos, line in enumerate(doc.lines, 1):
        run(
            s,
            "INSERT INTO org_sale_lines VALUES(:org,:sale,:pos,:sku,:units,:price)",
            sale=doc.id,
            pos=pos,
            **line.model_dump(),
        )
    access.event(s, user, "Sale booked", doc.id)
    return {"id": doc.id, "state": "Booked"}


def record(s, user, sid, kind, doc):
    production.lock(s)
    sale = run(
        s, "SELECT state,creator FROM org_sales WHERE org=:org AND id=:id", id=sid
    ).first()
    if not sale:
        raise Missing("Sales order not found.")
    if user["role"] == "sales" and sale.creator != user["login"]:
        raise HTTPException(403, "Only your own bookings can be cancelled.")
    if sale.state == "Cancelled":
        raise Conflict("This order is cancelled.")
    n = run(
        s, "SELECT COUNT(*) FROM org_movements WHERE org=:org AND sale=:sid", sid=sid
    ).scalar_one()
    stamp = now()
    note = ""
    if kind == "Cancel":
        if (
            n
            or run(
                s, "SELECT 1 FROM org_bills WHERE org=:org AND sale=:sid", sid=sid
            ).first()
        ):
            raise Conflict("A shipped or invoiced order cannot be cancelled.")
        state = "Cancelled"
        note = doc.reason
    else:
        stock = {
            line["sku"]: line
            for line in rows(
                s,
                "SELECT sku,units,sent,returned FROM sale_progress WHERE org=:org AND sale=:sid",
                sid=sid,
            )
        }
        source = return_source(s, sid, doc) if kind == "Return" else None
        if kind == "Dispatch" and sale.state == "Dispatched":
            raise Conflict("This order is fully dispatched.")
        if not isinstance(doc, Movement):
            if n:
                raise Conflict("Select remaining quantities for this order.")
            doc = Movement(
                id="D-" + uuid4().hex[:24].upper(),
                lines=[Part(sku=p["sku"], units=p["units"]) for p in stock.values()],
            )
        if doc.expected_moves is not None and doc.expected_moves != n:
            raise Conflict("This order changed. Refresh before continuing.")
        for line in doc.lines:
            current = stock.get(line.sku)
            if not current:
                raise Conflict("This product is not on the order.")
            limit = (
                current["units"] - current["sent"]
                if kind == "Dispatch"
                else current["sent"] - current["returned"]
            )
            if line.units > limit:
                raise Conflict(
                    f"{line.sku} allows at most {limit} units for this operation."
                )
            current["sent" if kind == "Dispatch" else "returned"] += line.units
        run(
            s,
            "INSERT INTO org_movements VALUES(:org,:id,:sale,:kind,:reason,:login,:stamp)",
            id=doc.id,
            sale=sid,
            kind=kind,
            reason=getattr(doc, "reason", ""),
            login=user["login"],
            stamp=stamp,
        )
        for line in doc.lines:
            run(
                s,
                "INSERT INTO org_movement_lines VALUES(:org,:id,:sale,:sku,:units)",
                id=doc.id,
                sale=sid,
                **line.model_dump(),
            )
        if kind == "Return":
            run(
                s, """INSERT INTO org_return_checks(org,movement,sale,dispatch,decision)
                      VALUES(:org,:movement,:sale,:dispatch,:decision)""",
                sale=sid, movement=doc.id, dispatch=source,
                decision="Pending" if doc.inspect else "Restocked",
            )
        state = (
            "Dispatched"
            if all(p["sent"] == p["units"] for p in stock.values())
            else "Booked"
        )
    run(
        s,
        """UPDATE org_sales SET state=:state,updated_by=:login,updated_at=:stamp,note=:note
        WHERE org=:org AND id=:sid""",
        state=state,
        login=user["login"],
        stamp=stamp,
        sid=sid,
        note=note,
    )
    access.event(
        s,
        user,
        {
            "Dispatch": "Sale dispatched",
            "Return": "Customer return",
            "Cancel": "Sale cancelled",
        }[kind],
        sid if kind == "Cancel" else sid + " / " + doc.id,
    )
    result = {"id": sid, "state": "Partial" if state == "Booked" else state}
    if kind != "Cancel":
        result["movement"] = doc.id
    return result
