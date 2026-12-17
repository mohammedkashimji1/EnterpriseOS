"""Company products, opening balances and stock-backed customer orders."""

import csv
import io
import re
from typing import Annotated, Literal

from fastapi import HTTPException, Request
from pydantic import Field, StringConstraints, ValidationError, model_validator

from . import access, production, valuation
from .contracts import Code, Confirm, Model, Name, Priced, Reversal
from .service import Conflict, Missing, now, rows, run

Count = Annotated[int, Field(strict=True, ge=0, le=1_000_000)]
Amount = Annotated[int, Field(strict=True, ge=0, le=100_000_000)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)]


class Product(Model):
    sku: Code
    name: Name
    kind: Literal["Component", "Finished"]
    unit: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)
    ] = "pcs"
    category: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=60)
    ] = ""
    description: Text = ""
    opening: Count = 0
    opening_cost: Amount = 0
    price: Amount = 0
    minimum: Count = 0
    version: int = Field(default=0, strict=True, ge=0, le=2_147_483_646)

    @model_validator(mode="after")
    def validate_cost(self):
        if self.kind == "Finished":
            if not self.price or self.opening_cost:
                raise ValueError(
                    "Finished products need a selling price and no component cost."
                )
        elif self.price or bool(self.opening) != bool(self.opening_cost):
            raise ValueError(
                "Enter an opening unit cost only for components with opening stock."
            )
        if any(
            "\x00" in v for v in (self.name, self.category, self.description, self.unit)
        ):
            raise ValueError("Check product text for invalid characters.")
        return self


class Sale(Priced):
    id: Code
    customer: Name


# One finished SKU pools all revisions of the exact design model.
FINISHED = """SELECT c.sku,c.name,c.unit,c.price,c.minimum,c.category,c.description,c.version,
    c.opening,c.kind,
    COALESCE((SELECT SUM(d.delta) FROM org_counts d WHERE d.org=c.org AND d.sku=c.sku),0) AS adjustment,
    COALESCE((SELECT SUM(b.quantity) FROM org_builds b WHERE b.org=c.org
        AND b.model=c.name AND b.state='Completed'),0) AS built,
    COALESCE((SELECT SUM(a.units) FROM org_sales a WHERE a.org=c.org
        AND a.sku=c.sku AND a.state='Booked'),0) AS booked,
    COALESCE((SELECT SUM(a.units) FROM org_sales a WHERE a.org=c.org
        AND a.sku=c.sku AND a.state='Dispatched'),0) AS dispatched
    FROM org_catalog c WHERE c.org=:org AND c.kind='Finished'"""


def finished(s, sku=None):
    items = rows(
        s, FINISHED + (" AND c.sku=:sku" if sku else "") + " ORDER BY c.name", sku=sku
    )
    for item in items:
        for key in ("built", "booked", "dispatched", "adjustment"):
            item[key] = int(item[key])
        item["on_hand"] = (
            item["opening"] + item["built"] + item["adjustment"] - item["dispatched"]
        )
        item["available"] = item["on_hand"] - item["booked"]
    return items


def enrich(s, u, data):
    rights = access.ACCESS[u["role"]]
    items = finished(s)
    if not ({"sell", "finance"} & rights):
        for item in items:
            item.pop("price")
    if "stock" in rights or "finance" in rights:
        inventory = {p["sku"]: p for p in data["stock"]}
        for item in rows(
            s,
            """SELECT sku,name,kind,category,unit,description,minimum,opening,opening_cost,version
                              FROM org_catalog WHERE org=:org AND kind='Component' ORDER BY name""",
        ):
            if "finance" not in rights:
                item.pop("opening_cost")
            balance = inventory[item["sku"]]
            item.update(
                adjustment=balance["adjustment"],
                available=balance["available"],
                on_hand=balance["on_hand"],
                booked=balance["reserved"],
            )
            items.append(item)
    data["products"] = items
    data["sales"] = []
    if {"sell", "finance", "dispatch"} & rights:
        fields = """id,sku,customer,units,state,creator,created_at,updated_at,updated_by,note,
            EXISTS(SELECT 1 FROM org_bills b WHERE b.org=org_sales.org AND b.sale=org_sales.id) AS invoiced"""
        if {"sell", "finance"} & rights:
            fields += ",price"
        condition = " AND creator=:login" if u["role"] == "sales" else ""
        data["sales"] = rows(
            s,
            "SELECT "
            + fields
            + " FROM org_sales WHERE org=:org"
            + condition
            + " ORDER BY updated_at DESC,id",
            login=u["login"],
        )
    if "finance" in rights:
        goods = valuation.register(s, True)
        data["costs"] = {
            key: goods[key]
            for key in ("materials", "labour", "overhead", "total", "pending", "units")
        }
        data["component_value"] = sum(p["value"] for p in data["stock"])


def save_product(s, u, doc):
    production.lock(s)
    old = (
        run(s, "SELECT * FROM org_catalog WHERE org=:org AND sku=:sku", sku=doc.sku)
        .mappings()
        .first()
    )
    if not doc.version:
        if old:
            raise Conflict(
                "SKU already exists. Edit the existing product or choose another SKU."
            )
        if (
            doc.kind == "Finished"
            and run(
                s,
                """SELECT 1 FROM org_catalog
                WHERE org=:org AND kind='Finished' AND name=:name""",
                name=doc.name,
            ).first()
        ):
            raise Conflict("This model already has a finished SKU.")
        run(
            s,
            """INSERT INTO org_catalog(org,sku,name,kind,category,unit,description,opening,opening_cost,price,minimum)
              VALUES(:org,:sku,:name,:kind,:category,:unit,:description,:opening,:opening_cost,:price,:minimum)""",
            **doc.model_dump(),
        )
        if doc.kind == "Component":
            run(
                s,
                "INSERT INTO org_products VALUES(:org,:sku,:name)",
                sku=doc.sku,
                name=doc.name,
            )
    else:
        if not old:
            raise Missing("Product not found.")
        if old["version"] != doc.version:
            raise Conflict("Product changed. Refresh before editing.")
        if any(
            old[k] != getattr(doc, k)
            for k in ("name", "kind", "opening", "opening_cost", "unit")
        ):
            raise Conflict(
                "Name, type, unit and opening balances are fixed to protect stock history."
            )
        run(
            s,
            """UPDATE org_catalog SET category=:category,description=:description,
            price=:price,minimum=:minimum,version=version+1 WHERE org=:org AND sku=:sku""",
            **doc.model_dump(),
        )
    access.event(s, u, "Product updated" if old else "Product added", doc.sku)
    return {"sku": doc.sku, "version": doc.version + 1}


def book(s, u, doc):
    production.lock(s)
    found = finished(s, doc.sku)
    if not found:
        raise Missing("Choose a finished product.")
    item = found[0]
    if doc.price != item["price"]:
        raise Conflict("Selling price changed. Refresh before booking.")
    if doc.units > item["available"]:
        raise Conflict(
            f"Only {item['available']} units are available. Refresh before booking."
        )
    if "\x00" in doc.customer:
        raise Conflict("Check customer name.")
    run(
        s,
        """INSERT INTO org_sales(org,id,customer,sku,units,price,state,creator,created_at,updated_by,updated_at)
            VALUES(:org,:id,:customer,:sku,:units,:price,'Booked',:login,:stamp,:login,:stamp)""",
        login=u["login"],
        stamp=now(),
        **doc.model_dump(),
    )
    access.event(s, u, "Sale booked", doc.id)
    return {"id": doc.id, "state": "Booked"}


def change(s, u, sid, state, note=""):
    production.lock(s)
    row = (
        run(
            s, "SELECT state,creator FROM org_sales WHERE org=:org AND id=:sid", sid=sid
        )
        .mappings()
        .first()
    )
    if not row:
        raise Missing("Sales order not found.")
    if u["role"] == "sales" and row["creator"] != u["login"]:
        raise HTTPException(403, "Only your own bookings can be cancelled.")
    if (
        state == "Cancelled"
        and run(
            s, "SELECT 1 FROM org_bills WHERE org=:org AND sale=:sid", sid=sid
        ).first()
    ):
        raise Conflict("An invoiced sale cannot be cancelled.")
    if row["state"] != "Booked":
        raise Conflict("This order is already closed.")
    run(
        s,
        """UPDATE org_sales SET state=:state,updated_by=:login,updated_at=:stamp,note=:note
        WHERE org=:org AND id=:sid""",
        state=state,
        login=u["login"],
        stamp=now(),
        sid=sid,
        note=note,
    )
    access.event(s, u, "Sale " + state.lower(), sid)
    return {"id": sid, "state": state}


class ImportFile(Model):
    content: str = Field(min_length=1, max_length=500_000)
    preview: bool = Field(strict=True)


HEADER = (
    "sku,name,kind,unit,category,description,opening,opening_cost_inr,price_inr,minimum"
)


def parse_file(content):
    def amount(value):
        if not re.fullmatch(r"[0-9]{1,7}(\.[0-9]{1,2})?", value or "0"):
            raise ValueError("Enter INR with at most two decimal places.")
        whole, _, decimal = value.partition(".")
        return int(whole or "0") * 100 + int(decimal.ljust(2, "0"))

    reader = csv.reader(io.StringIO(content.lstrip("\ufeff"), newline=""), strict=True)
    result = []
    seen = set()
    try:
        if next(reader, []) != HEADER.split(","):
            raise Conflict("Use the exact column headings in the CSV template.")
        for fields in reader:
            if not fields:
                continue
            line = reader.line_num
            if len(result) >= 500:
                raise Conflict("Import up to 500 products at a time.")
            if len(fields) != 10:
                raise Conflict(f"Row {line} must have 10 columns.")
            (
                sku,
                name,
                kind,
                unit,
                category,
                description,
                opening,
                cost,
                price,
                minimum,
            ) = [v.strip() for v in fields]
            try:
                if not all(
                    re.fullmatch("[0-9]{1,7}", v or "0") for v in (opening, minimum)
                ):
                    raise ValueError("Quantities must be whole numbers.")
                product = Product(
                    sku=sku.upper(),
                    name=name,
                    kind=kind.title(),
                    unit=unit or "pcs",
                    category=category,
                    description=description,
                    opening=int(opening or "0"),
                    opening_cost=amount(cost),
                    price=amount(price),
                    minimum=int(minimum or "0"),
                )
            except ValidationError as exc:
                err = exc.errors()[0]
                field = err["loc"][0] if err["loc"] else "product"
                raise Conflict(f"Row {line}, {field} · {err['msg']}") from exc
            except ValueError as exc:
                raise Conflict(f"Row {line} · {exc}") from exc
            if product.sku in seen:
                raise Conflict(f"Row {line} · duplicate SKU {product.sku}.")
            result.append(product)
            seen.add(product.sku)
    except csv.Error as exc:
        raise Conflict(f"Check CSV formatting near row {reader.line_num}.") from exc
    if not result:
        raise Conflict("Add at least one product under the headings.")
    return result


def install(api):
    @api.post("/api/products/import", tags=["Catalogue"])
    def import_file(doc: ImportFile, request: Request):
        with access.authorized(request, "catalog", not doc.preview) as (s, u):
            items = parse_file(doc.content)
            if not doc.preview:
                production.lock(s)
            existing = rows(s, "SELECT sku,kind,name FROM org_catalog WHERE org=:org")
            skus = {r["sku"] for r in existing}
            finished_names = {r["name"] for r in existing if r["kind"] == "Finished"}
            for item in items:
                if item.sku in skus:
                    raise Conflict(
                        f"{item.sku} already exists. Imports only add new products."
                    )
                if item.kind == "Finished":
                    if item.name in finished_names:
                        raise Conflict(
                            f"{item.sku} repeats an existing finished model."
                        )
                    finished_names.add(item.name)
            if not doc.preview:
                for item in items:
                    save_product(s, u, item)
            return {
                "count": len(items),
                "components": sum(p.kind == "Component" for p in items),
                "sample": [p.model_dump() for p in items[:5]],
            }

    @api.post("/api/products", tags=["Catalogue"], status_code=201)
    def product(doc: Product, request: Request):
        """Use version zero to create or the current version to update details."""
        with access.authorized(request, "catalog", True) as (s, u):
            return save_product(s, u, doc)

    @api.post("/api/sales", tags=["Sales"], status_code=201)
    def create(doc: Sale, request: Request):
        with access.authorized(request, "sell", True) as (s, u):
            return book(s, u, doc)

    @api.post("/api/sales/{sid}/cancel", tags=["Sales"])
    def cancel(sid: Code, doc: Reversal, request: Request):
        with access.authorized(request, "sell", True) as (s, u):
            return change(s, u, sid, "Cancelled", doc.reason)

    @api.post("/api/sales/{sid}/dispatch", tags=["Sales"])
    def dispatch(sid: Code, doc: Confirm, request: Request):
        with access.authorized(request, "dispatch", True) as (s, u):
            return change(s, u, sid, "Dispatched")
