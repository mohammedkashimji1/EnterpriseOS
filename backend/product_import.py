"""Read only the product rows of a catalogue export. Never replace the live database."""

import base64
import csv
import io
import json
import re
import sqlite3
from contextlib import closing
from decimal import Decimal

from .service import Conflict

COLUMNS = (
    "sku", "name", "kind", "unit", "category", "description",
    "opening", "opening_cost_inr", "price_inr", "minimum",
)
ALIASES = {
    "product_code": "sku", "item_code": "sku", "product_sku": "sku",
    "product_name": "name", "item_name": "name", "product_type": "kind", "type": "kind",
    "uom": "unit", "stock": "opening", "quantity": "opening", "opening_stock": "opening",
    "opening_quantity": "opening", "unit_cost_inr": "opening_cost_inr",
    "unit_cost": "opening_cost_inr", "opening_cost": "opening_cost_inr",
    "price": "price_inr", "selling_price": "price_inr", "selling_price_inr": "price_inr",
    "minimum_stock": "minimum", "reorder_level": "minimum",
}
LIMIT = 500_000
DB_LIMIT = 5_000_000


def columns(names):
    fields = []
    for name in names:
        key = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
        field = ALIASES.get(key, key)
        if field not in COLUMNS:
            raise Conflict(f"Unknown column {name[:60]}. Use the product template.")
        if field in fields:
            raise Conflict(f"Duplicate column for {field}.")
        fields.append(field)
    if not {"sku", "name", "kind"} <= set(fields):
        raise Conflict("Include SKU, name and kind. See the CSV template.")
    return fields


def unique_object(pairs):
    if len(dict(pairs)) != len(pairs):
        raise Conflict("Repeated field in JSON. Use each product key once.")
    return dict(pairs)


def records(content, source):
    if source == "sqlite":
        yield from database(content)
        return
    if len(content.encode("utf-8")) > LIMIT:
        raise Conflict("Use a text file of at most 500 KB.")
    content = content.lstrip("\ufeff")
    if source == "json":
        data = json.loads(content, parse_float=Decimal, object_pairs_hook=unique_object)
        if isinstance(data, dict):
            data = data.get("products")
        if not isinstance(data, list):
            raise Conflict("Use a JSON product array or an object with a products array.")
        for row in data:
            if not isinstance(row, dict):
                raise Conflict("Each product must be a JSON object.")
            yield columns(row.keys()), list(row.values())
    else:
        rows = csv.reader(io.StringIO(content, newline=""), strict=True)
        fields = columns(next(rows, []))
        for row in rows:
            if row:
                yield fields, row


def database(content):
    raw = base64.b64decode(content, validate=True)
    if len(raw) > DB_LIMIT or not raw.startswith(b"SQLite format 3\x00"):
        raise Conflict("Choose a standalone SQLite database up to 5 MB.")
    if not hasattr(sqlite3.Connection, "deserialize"):
        raise Conflict("This Python build needs a CSV or JSON export instead.")
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(raw)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA temp_store=MEMORY")
        if hasattr(db, "setconfig") and hasattr(sqlite3, "SQLITE_DBCONFIG_DEFENSIVE"):
            db.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, LIMIT)
        db.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        db.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 64)
        budget = iter(range(2000))
        db.set_progress_handler(lambda: next(budget, None) is None, 1000)
        table = db.execute(
            "SELECT type FROM pragma_table_list WHERE schema='main' AND name='products' COLLATE NOCASE"
        ).fetchone()
        if table != ("table",):
            raise Conflict("Use an ordinary SQLite table named products. Views are unsupported.")
        if any(col[6] for col in db.execute("PRAGMA main.table_xinfo('products')")):
            raise Conflict("Use plain product columns without generated values.")
        result = db.execute("SELECT * FROM main.products LIMIT 501")
        fields = columns([col[0] for col in result.description])
        for row in result:
            yield fields, row


def canonical_csv(content, source):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(COLUMNS)
    try:
        for i, (fields, row) in enumerate(records(content, source), 1):
            if i > 500:
                raise Conflict("Import up to 500 products at a time.")
            if len(row) != len(fields):
                raise Conflict(f"Product {i} has a different number of columns.")
            entry = {}
            for field, value in zip(fields, row):
                if value is None:
                    continue
                if isinstance(value, (bool, bytes, list, dict)):
                    raise Conflict(f"Check product {i}, field {field}. Use text or numbers.")
                entry[field] = str(value).strip()
            kind = entry["kind"].lower()
            if kind in ("finished product", "finished goods"):
                entry["kind"] = "Finished"
            elif kind == "raw material":
                entry["kind"] = "Component"
            writer.writerow([entry.get(k, "") for k in COLUMNS])
            if output.tell() > LIMIT:
                raise Conflict("Split the catalogue into smaller files.")
    except (ValueError, KeyError, csv.Error, RecursionError, sqlite3.Error, OverflowError) as exc:
        if isinstance(exc, Conflict):
            raise
        raise Conflict("Cannot read this catalogue. Check the file type, columns and values.") from exc
    return output.getvalue()
