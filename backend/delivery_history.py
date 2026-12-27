"""Evaluate completed purchases in isolation. No order or receipt is created."""

import csv
from datetime import date
from io import StringIO

from pydantic import Field

from . import suppliers
from .contracts import Model, Name
from .service import Conflict, business_day

HEADER = ["order_id", "supplier", "ordered_on", "promised_on", "delivered_on", "recorded_on"]
MAX_ROWS = 5000
MAX_BYTES = 500_000


class CompanyHistory(Model):
    company: Name


class HistoryFile(CompanyHistory):
    content: str = Field(min_length=1, max_length=MAX_BYTES)


def parse_date(value):
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError
    return day


def read_history(content, today):
    try:
        if len(content.encode("utf-8")) > MAX_BYTES:
            raise Conflict("Use a CSV file up to 500 KB.")
    except UnicodeError as exc:
        raise Conflict("Save the CSV as UTF-8.") from exc
    reader = csv.reader(StringIO(content.lstrip("\ufeff"), newline=""), strict=True)
    seen = set()
    history = []
    try:
        if [key.strip().lower() for key in next(reader, [])] != HEADER:
            raise Conflict("Use the six columns in the delivery history template, in order.")
        for row in reader:
            if not row:
                continue
            number = reader.line_num
            if len(history) >= MAX_ROWS:
                raise Conflict("Use up to 5,000 orders per check.")
            if len(row) != len(HEADER):
                raise Conflict(f"Row {number} needs six columns.")
            ref, name, *dates = [value.strip() for value in row]
            if not ref or not name or max(len(ref), len(name)) > 80 or any(
                ord(c) < 32 for c in ref + name
            ):
                raise Conflict(f"Row {number} needs an order ID and supplier of up to 80 characters each.")
            if ref.casefold() in seen:
                raise Conflict(f"Row {number} repeats an order ID. Include each completed order once.")
            seen.add(ref.casefold())
            try:
                opened, due, delivered, known = map(parse_date, dates)
            except ValueError as exc:
                raise Conflict(f"Row {number} needs four valid dates in YYYY-MM-DD format.") from exc
            if due < opened or delivered < opened:
                raise Conflict(f"Row {number} has a promise or delivery before the order.")
            if known < delivered or known > today:
                raise Conflict(f"Row {number} needs a recording date from delivery through today.")
            history.append(suppliers.outcome(ref, name, opened, due, delivered, known))
    except csv.Error as exc:
        raise Conflict(f"Check CSV formatting near row {reader.line_num}.") from exc
    if not history:
        raise Conflict("Include at least one completed order under the headings.")
    return history


def evaluate_file(content):
    today = business_day()
    return summarize(read_history(content, today), today)


def evaluate_company(orders):
    today = business_day()
    _, _, history, excluded = suppliers.collect(orders, today)
    return summarize(history, today, excluded)


def summarize(history, today, excluded=None):
    forecasts = suppliers.schedule_forecasts(history)
    return {
        "as_of": today,
        "first_order": min((row["opened"] for row in history), default=None),
        "last_order": max((row["opened"] for row in history), default=None),
        "excluded": excluded,
        "orders": len(history),
        "risk": suppliers.evaluate(history),
        "suppliers": [
            dict(supplier=name, **forecasts[name])
            for name in sorted(forecasts, key=str.casefold)
        ],
    }
