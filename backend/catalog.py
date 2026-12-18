"""Company products, opening balances and stock-backed customer orders."""

import csv
import io
import re
from typing import Annotated, Literal

from fastapi import Request
from pydantic import Field, StringConstraints, ValidationError, model_validator

from . import access, fulfilment, production, valuation
from .product_import import canonical_csv
from .contracts import Code, Confirm, Model, Name, Priced, Reversal
from .service import Conflict, Missing, rows, run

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
    COALESCE((SELECT SUM(a.units-a.sent) FROM sale_progress a WHERE a.org=c.org
        AND a.sku=c.sku AND a.state='Booked'),0) AS booked,
    COALESCE((SELECT SUM(a.sent-a.restocked) FROM sale_progress a WHERE a.org=c.org
        AND a.sku=c.sku AND a.state<>'Cancelled'),0) AS dispatched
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
        data["sales"] = fulfilment.orders(s, u, bool({"sell", "finance"} & rights))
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


class ImportFile(Model):
    content: str = Field(min_length=1, max_length=6_666_668)
    source: Literal["csv", "json", "sqlite"] = "csv"
    destination: str | None = None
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
            if doc.destination is not None and doc.destination != s.org:
                raise Conflict("Company changed. Reopen the import and confirm the destination.")
            items = parse_file(canonical_csv(doc.content, doc.source))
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
                "items": [p.model_dump() for p in items] if doc.preview else [],
                "destination": s.org,
            }

    @api.post("/api/products", tags=["Catalogue"], status_code=201)
    def product(doc: Product, request: Request):
        """Use version zero to create or the current version to update details."""
        with access.authorized(request, "catalog", True) as (s, u):
            return save_product(s, u, doc)

    @api.post("/api/sales", tags=["Sales"], status_code=201)
    def create(doc: Sale | fulfilment.Sale, request: Request):
        with access.authorized(request, "sell", True) as (s, u):
            production.lock(s)
            if isinstance(doc, Sale):
                doc = fulfilment.Sale(
                    id=doc.id,
                    customer=doc.customer,
                    lines=[Priced(sku=doc.sku, price=doc.price, units=doc.units)],
                )
            return fulfilment.book(s, u, doc, finished(s))

    @api.post("/api/sales/{sid}/cancel", tags=["Sales"])
    def cancel(sid: Code, doc: Reversal, request: Request):
        with access.authorized(request, "sell", True) as (s, u):
            return fulfilment.record(s, u, sid, "Cancel", doc)

    @api.post("/api/sales/{sid}/dispatch", tags=["Sales"])
    def dispatch(sid: Code, doc: fulfilment.Movement | Confirm, request: Request):
        with access.authorized(request, "dispatch", True) as (s, u):
            return fulfilment.record(s, u, sid, "Dispatch", doc)

    @api.post("/api/sales/{sid}/returns", tags=["Sales"], status_code=201)
    def customer_return(sid: Code, doc: fulfilment.CustomerReturn, request: Request):
        with access.authorized(request, "dispatch", True) as (s, u):
            return fulfilment.record(s, u, sid, "Return", doc)

    @api.post("/api/sales/{sid}/returns/{movement}/inspect", tags=["Sales"])
    def inspection(sid: Code, movement: Code, doc: fulfilment.Decision, request: Request):
        with access.authorized(request, "dispatch", True) as (s, u):
            return fulfilment.inspect_return(s, u, sid, movement, doc)

    @api.post("/api/sales/{sid}/returns/{movement}/damage", tags=["Sales"], status_code=201)
    def damage(sid: Code, movement: Code, doc: fulfilment.DamageAction, request: Request):
        with access.authorized(request, "dispatch", True) as (s, u):
            return fulfilment.resolve_damage(s, u, sid, movement, doc)
