"""Company directory, sales billing, attendance and management accounts."""

import json
from datetime import date
from typing import Annotated, Literal

from fastapi import Request
from pydantic import Field, StringConstraints, model_validator

from . import access, customer_credit
from .contracts import Code, Model, Name, Reversal
from .production import lock
from .service import Conflict, Missing, business_day, rows, run

Money = Annotated[int, Field(strict=True, ge=0, le=500_000_000_000_000)]
Period = Annotated[str, StringConstraints(pattern=r"^20\d\d-(0[1-9]|1[0-2])$")]
Region = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, max_length=60, pattern=r"^\d{2} [A-Za-z][A-Za-z .&-]*$"
    ),
]
Address = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
GSTIN = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_upper=True,
        pattern=r"^([0-9]{2}[A-Za-z]{5}[0-9]{4}[A-Za-z][0-9A-Za-z]Z[0-9A-Za-z])?$",
    ),
]


class Contact(Model):
    kind: Literal["Customer", "Supplier", "Company"]
    name: Name
    phone: str = Field(default="", max_length=30, pattern=r"^[0-9 +().-]*$")
    email: str = Field(
        default="", max_length=120, pattern=r"^([^@\s]+@[^@\s]+\.[^@\s]+)?$"
    )
    address: Address = ""
    region: Region | Literal[""] = ""
    gstin: GSTIN = ""
    version: int = Field(default=0, strict=True, ge=0, le=2_000_000_000)

    @model_validator(mode="after")
    def check(self):
        if self.gstin and self.region[:2] != self.gstin[:2]:
            raise ValueError("GSTIN and registration state codes must match.")
        if self.kind == "Company" and not (self.gstin and self.address and self.region):
            raise ValueError("Complete the seller address, GSTIN and state.")
        return self


class BillingTerms(Model):
    dispatch: Name | None = None
    sale: Code
    place: Region
    ship_to: Address = ""
    local_type: Literal["SGST", "UTGST"] = "SGST"
    reverse_charge: bool = Field(default=False, strict=True)
    seller_version: int = Field(ge=1, strict=True)
    buyer_version: int = Field(ge=1, strict=True)


class TaxTerms(Model):
    hsn: str = Field(pattern=r"^[0-9]{4}([0-9]{2}){0,2}$")
    rate: int = Field(
        strict=True, ge=0, le=10000, description="GST rate in basis points"
    )
    unit_cost: int = Field(strict=True, ge=0, le=1_000_000_000)


class Bill(BillingTerms, TaxTerms):
    """Backwards-compatible single-item invoice."""


class TaxLine(TaxTerms):
    sku: Code


class OrderBill(BillingTerms):
    lines: list[TaxLine] = Field(min_length=1, max_length=20)


class Payment(Model):
    id: Code
    bill: Code
    amount: Money
    method: Literal["Bank", "UPI", "Cash", "Card", "Other"]


class Attendance(Model):
    employee: Name
    dated: date
    state: Literal["Present", "Half day", "Paid leave", "Absent"]


class Wages(Model):
    employee: Name
    period: Period
    daily: int = Field(gt=0, le=100_000_000, strict=True)
    bonus: Money = 0
    deductions: Money = 0
    deduction_rate: int = Field(
        default=0,
        strict=True,
        ge=0,
        le=10000,
        description="Basis points applied to gross pay",
    )
    in_cost: bool = Field(default=False, strict=True)
    expected_half_days: int = Field(ge=0, le=62, strict=True)


class Expense(Model):
    id: Code
    dated: date
    category: Name
    note: Name
    amount: Money


def contacts(s, u):
    rights = access.ACCESS[u["role"]]
    if "directory" not in rights:
        if "sell" in rights:
            return rows(
                s,
                """SELECT name,kind FROM org_contacts
                WHERE org=:org AND kind='Customer' ORDER BY name""",
            )
        return []
    people = rows(
        s,
        """SELECT kind,name,phone,email,address,region,gstin,version
        FROM org_contacts WHERE org=:org ORDER BY kind,name""",
    )
    known = {(p["kind"], p["name"]) for p in people}
    for p in rows(
        s,
        """SELECT 'Customer' AS kind,customer AS name FROM org_sales WHERE org=:org
                       UNION SELECT 'Supplier',name FROM org_suppliers WHERE org=:org ORDER BY name""",
    ):
        if (p["kind"], p["name"]) not in known:
            people.append(
                dict(p, version=0, email="", phone="", address="", region="", gstin="")
            )
    return people


def save_contact(s, u, doc):
    lock(s)
    values = doc.model_dump()
    if doc.kind == "Company":
        existing = run(
            s, "SELECT name FROM org_contacts WHERE org=:org AND kind='Company'"
        ).scalar()
        if existing and existing != doc.name:
            raise Conflict("Edit the existing seller profile.")
    if doc.version:
        changed = run(
            s,
            """UPDATE org_contacts SET phone=:phone,email=:email,address=:address,
          region=:region,gstin=:gstin,version=version+1 WHERE org=:org AND kind=:kind
          AND name=:name AND version=:version""",
            **values,
        ).rowcount
        if changed != 1:
            raise Conflict("Contact changed. Refresh before saving.")
    else:
        run(
            s,
            """INSERT INTO org_contacts VALUES
            (:org,:kind,:name,:phone,:email,:address,:gstin,:region,1)""",
            **values,
        )
    access.event(s, u, "Contact saved", doc.kind + " / " + doc.name)
    return {"version": doc.version + 1}


def bills(s):
    data = rows(
        s,
        """SELECT b.id,b.sale,b.dispatch,b.dated,b.details,b.revenue,b.cost,b.cgst,b.local_tax,
          b.igst,b.total,b.creator,CASE WHEN a.state='Booked' AND EXISTS (SELECT 1 FROM org_movements m WHERE m.org=a.org AND m.sale=a.id) THEN 'Partial' ELSE a.state END AS shipment FROM org_bills b
          JOIN org_sales a ON a.org=b.org AND a.id=b.sale
          WHERE b.org=:org ORDER BY b.dated DESC,b.id DESC""",
    )
    index = {b["id"]: b for b in data}
    for b in data:
        customer_credit.normalise(b)
    for payment in rows(
        s,
        """SELECT p.id,p.bill,p.amount,p.method,p.dated,p.creator,
                  r.dated AS reversed_on,r.reason AS reversal_reason,r.creator AS reversed_by
                FROM org_payments p LEFT JOIN org_payment_reversals r
                ON p.org=r.org AND p.id=r.payment WHERE p.org=:org ORDER BY p.dated DESC,p.id""",
    ):
        b = index[payment["bill"]]
        b["payments"].append(payment)
        if not payment["reversed_on"]:
            b["balance"] -= payment["amount"]
    customer_credit.apply(s, index)
    return data


def invoice(s, u, doc):
    lock(s)
    sale = (
        run(
            s,
            """SELECT a.id,a.customer,a.sku,a.units,a.price,a.state,p.name,p.unit
         FROM org_sales a JOIN org_catalog p ON p.org=a.org AND p.sku=a.sku
         WHERE a.org=:org AND a.id=:id""",
            id=doc.sale,
        )
        .mappings()
        .first()
    )
    if not sale:
        raise Missing("Sales order not found.")
    if sale["state"] == "Cancelled" or "\x00" in (doc.dispatch or ""):
        raise Conflict("Select an active order and valid dispatch.")
    existing = rows(s, "SELECT dispatch FROM org_bills WHERE org=:org AND sale=:id", id=doc.sale)
    if any(not doc.dispatch or not row["dispatch"] or row["dispatch"] == doc.dispatch for row in existing):
        raise Conflict("This order or dispatch has already been invoiced.")
    if doc.dispatch and run(
        s, """SELECT 1 FROM org_movements m LEFT JOIN org_return_checks c
              ON m.org=c.org AND m.id=c.movement WHERE m.org=:org AND m.sale=:sale
              AND m.kind='Return' AND c.dispatch IS NULL""", sale=doc.sale,
    ).first():
        raise Conflict("Older unallocated returns require one invoice for the entire order.")

    def party(kind, version, name=None):
        row = (
            run(
                s,
                """SELECT name,address,region,gstin,version FROM org_contacts WHERE org=:org AND kind=:kind"""
                + (" AND name=:name" if name else ""),
                kind=kind,
                name=name,
            )
            .mappings()
            .first()
        )
        if (
            not row
            or not row["address"]
            or not row["region"]
            or row["version"] != version
        ):
            raise Conflict(
                "Complete or refresh both addresses and states in Contacts first."
            )
        return dict(row)

    seller = party("Company", doc.seller_version)
    buyer = party("Customer", doc.buyer_version, sale["customer"])
    products = rows(
        s,
        """SELECT l.sku,l.price,l.units,p.name,p.unit FROM org_sale_lines l
        JOIN org_catalog p ON l.org=p.org AND l.sku=p.sku
        WHERE l.org=:org AND l.sale=:sale ORDER BY l.position""",
        sale=doc.sale,
    )
    if doc.dispatch:
        sent = rows(
            s, """SELECT l.sku,l.units FROM org_movement_lines l JOIN org_movements m
                  ON l.org=m.org AND l.movement=m.id
                  WHERE m.org=:org AND m.sale=:sale AND m.id=:dispatch AND m.kind='Dispatch'""",
            sale=doc.sale, dispatch=doc.dispatch,
        )
        quantities = {r["sku"]: r["units"] for r in sent}
        products = [dict(p, units=quantities[p["sku"]]) for p in products if p["sku"] in quantities]
        if not products:
            raise Conflict("Choose a dispatch on this order.")
    if isinstance(doc, Bill):
        terms = {products[0]["sku"]: doc}
        supplied = 1
    else:
        terms = {t.sku: t for t in doc.lines}
        supplied = len(doc.lines)
    if (
        not products
        or supplied != len(products)
        or set(terms) != {p["sku"] for p in products}
    ):
        raise Conflict("Enter tax and cost details once for each order line.")
    bid, dated = customer_credit.series(s, "org_bills", "INV")
    local = seller["region"][:2] == doc.place[:2]
    lines = []
    for product in products:
        t = terms[product["sku"]]
        base = product["price"] * product["units"]
        rate = 0 if doc.reverse_charge else t.rate
        half = (base * rate + 10000) // 20000 if local else 0
        integrated = 0 if local else (base * rate + 5000) // 10000
        lines.append(
            dict(
                product,
                hsn=t.hsn,
                rate=t.rate,
                revenue=base,
                cost=t.unit_cost * product["units"],
                cgst=half,
                local_tax=half,
                igst=integrated,
                total=base + 2 * half + integrated,
            )
        )
    amounts = customer_credit.totals(lines)
    if max(amounts.values()) > 9_007_199_254_740_991:
        raise Conflict("This invoice exceeds the supported amount.")
    details = dict(
        seller=seller,
        buyer=buyer,
        ship_to=doc.ship_to or buyer["address"],
        place=doc.place,
        local=local,
        local_type=doc.local_type,
        reverse_charge=doc.reverse_charge,
        lines=lines,
    )
    if len(lines) == 1:
        details.update(
            {
                k: lines[0][k]
                for k in ("sku", "name", "unit", "units", "price", "hsn", "rate")
            }
        )
    run(
        s,
        """INSERT INTO org_bills VALUES(:org,:id,:sale,:dated,:details,:revenue,:cost,:cgst,
        :local_tax,:igst,:total,:creator,:dispatch)""",
        dispatch=doc.dispatch,
        id=bid,
        sale=doc.sale,
        dated=dated,
        details=json.dumps(details),
        creator=u["login"],
        **amounts,
    )
    total = amounts["total"]
    access.event(s, u, "Invoice recorded", bid + " / " + doc.sale)
    return {"id": bid, "total": total}


def payment(s, u, doc):
    lock(s)
    remaining = customer_credit.balance(s, doc.bill)
    if not 0 < doc.amount <= remaining:
        raise Conflict("Payment must be positive and cannot exceed the unpaid balance.")
    run(
        s,
        "INSERT INTO org_payments VALUES(:org,:id,:bill,:amount,:method,:dated,:creator)",
        **doc.model_dump(),
        dated=business_day().isoformat(),
        creator=u["login"],
    )
    access.event(s, u, "Customer payment recorded", doc.bill + " / " + doc.id)
    return {"balance": int(remaining) - doc.amount}


def members(s):
    return rows(
        s,
        """SELECT m.login,u.name,m.active,m.role FROM membership m JOIN users u
        ON u.login=m.login WHERE m.org=:org ORDER BY u.name""",
    )


def attendance(s, u, doc):
    lock(s)
    if doc.dated > business_day():
        raise Conflict("Choose today or an earlier date.")
    if not any(m["login"] == doc.employee and m["active"] for m in members(s)):
        raise Missing("Active employee not found.")
    day = doc.dated.isoformat()
    if run(
        s,
        "SELECT 1 FROM org_payroll WHERE org=:org AND employee=:employee AND period=:period",
        employee=doc.employee,
        period=day[:7],
    ).first():
        raise Conflict("Attendance for a finalised pay period is locked.")
    run(
        s,
        """INSERT INTO org_attendance VALUES(:org,:employee,:day,:state,:login)
        ON CONFLICT(org,employee,dated) DO UPDATE SET state=:state,creator=:login""",
        employee=doc.employee,
        day=day,
        state=doc.state,
        login=u["login"],
    )
    access.event(
        s, u, "Attendance saved", doc.employee + " / " + day + " / " + doc.state
    )
    return {"ok": True}


def payroll(s, u, doc):
    lock(s)
    today = business_day()
    if doc.period >= today.isoformat()[:7]:
        raise Conflict("Finalise only a completed calendar month.")
    attendance_rows = rows(
        s,
        """SELECT state FROM org_attendance WHERE org=:org AND employee=:employee
                  AND dated LIKE :pattern""",
        employee=doc.employee,
        pattern=doc.period + "-%",
    )
    if not attendance_rows:
        raise Conflict("Record attendance for this employee and month first.")
    half_days = sum(
        {"Present": 2, "Paid leave": 2, "Half day": 1, "Absent": 0}[r["state"]]
        for r in attendance_rows
    )
    if half_days != doc.expected_half_days:
        raise Conflict("Attendance changed. Refresh and review pay.")
    gross = (doc.daily * half_days + 1) // 2 + doc.bonus
    rate_amount = (gross * doc.deduction_rate + 5000) // 10000
    net = gross - doc.deductions - rate_amount
    if net < 0:
        raise Conflict("Deductions exceed gross pay.")
    run(
        s,
        """INSERT INTO org_payroll VALUES(:org,:employee,:period,:through_day,:daily,:half_days,
         :bonus,:deductions,:gross,:net,:included,:login,NULL,:deduction_rate,:rate_amount)""",
        employee=doc.employee,
        period=doc.period,
        through_day=today.isoformat(),
        daily=doc.daily,
        half_days=half_days,
        bonus=doc.bonus,
        deductions=doc.deductions + rate_amount,
        deduction_rate=doc.deduction_rate,
        rate_amount=rate_amount,
        gross=gross,
        net=net,
        included=int(doc.in_cost),
        login=u["login"],
    )
    access.event(s, u, "Payroll finalised", doc.employee + " / " + doc.period)
    return {"gross": gross, "net": net}


def report(s, period):
    def amount(table, col, field, extra=""):
        # Identifiers are constants below. Only the selected month comes from the request.
        return int(
            run(
                s,
                f"SELECT COALESCE(SUM({col}),0) FROM {table} WHERE org=:org AND {field} LIKE :key "
                + extra,
                key=period + "%",
            ).scalar_one()
        )

    credits = amount("org_customer_credits", "revenue", "dated")
    refunds = amount("org_refunds", "amount", "dated")
    sales = amount("org_bills", "revenue", "dated") - credits
    cost = amount("org_bills", "cost", "dated") - amount(
        "org_customer_credits", "cost", "dated"
    )
    expense = amount("org_expenses", "amount", "dated")
    wages = amount("org_payroll", "gross", "period", "AND in_cost=0")
    return dict(
        period=period,
        sales=sales,
        cost=cost,
        gross=sales - cost,
        expenses=expense,
        payroll=wages,
        net=sales - cost - expense - wages,
        credits=credits,
        refunds=refunds,
        collections=amount("org_payments", "amount", "dated")
        - refunds
        - amount("org_payment_reversals", "amount", "dated"),
        reversals=amount("org_payment_reversals", "amount", "dated"),
        tax=amount("org_bills", "cgst+local_tax+igst", "dated")
        - amount("org_customer_credits", "cgst+local_tax+igst", "dated"),
    )


class PayKey(Model):
    employee: Name
    period: Period


def install(api):
    @api.post("/api/contacts")
    def save(doc: Contact, request: Request):
        with access.authorized(request, "directory", True) as (s, u):
            return save_contact(s, u, doc)

    @api.get("/api/billing")
    def billing(request: Request):
        with access.authorized(request, "finance") as (s, u):
            return bills(s)

    @api.post("/api/billing", status_code=201)
    def issue(doc: Bill | OrderBill, request: Request):
        with access.authorized(request, "finance", True) as (s, u):
            return invoice(s, u, doc)

    @api.post("/api/billing/{bill_id}/credits", status_code=201)
    def issue_credit(bill_id: Code, doc: customer_credit.Credit, request: Request):
        with access.authorized(request, "finance", True) as (s, u):
            return customer_credit.issue(s, u, bill_id, doc, bills)

    @api.post("/api/refunds", status_code=201)
    def refund(doc: Payment, request: Request):
        with access.authorized(request, "finance", True) as (s, u):
            return customer_credit.refund(s, u, doc)

    @api.post("/api/payments", status_code=201)
    def receive(doc: Payment, request: Request):
        with access.authorized(request, "finance", True) as (s, u):
            return payment(s, u, doc)

    @api.post("/api/payments/{payment_id}/reverse")
    def reverse_payment(payment_id: Code, doc: Reversal, request: Request):
        with access.authorized(request, "finance", True) as (s, u):
            lock(s)
            row = run(
                s,
                """SELECT p.bill,p.amount,r.payment FROM org_payments p
                LEFT JOIN org_payment_reversals r ON r.org=p.org AND r.payment=p.id
                WHERE p.org=:org AND p.id=:id""",
                id=payment_id,
            ).first()
            if not row:
                raise Missing("Payment not found.")
            if row.payment:
                raise Conflict("This payment has already been reversed.")
            if run(
                s,
                "SELECT 1 FROM org_refunds WHERE org=:org AND bill=:bill",
                bill=row.bill,
            ).first():
                raise Conflict(
                    "This invoice has a recorded refund. Payment reversal is locked."
                )
            run(
                s,
                """INSERT INTO org_payment_reversals VALUES(:org,:id,:amount,:dated,:reason,:creator)""",
                id=payment_id,
                amount=row.amount,
                dated=business_day().isoformat(),
                reason=doc.reason,
                creator=u["login"],
            )
            access.event(s, u, "Payment reversed", row.bill + " / " + payment_id)
            return {"id": payment_id}

    @api.get("/api/people")
    def people(request: Request, period: Period):
        with access.authorized(request, "payroll") as (s, u):
            return dict(
                members=members(s),
                attendance=rows(
                    s,
                    """SELECT employee,dated,state FROM org_attendance
              WHERE org=:org AND dated LIKE :day ORDER BY dated DESC,employee""",
                    day=period + "-%",
                ),
                wages=rows(
                    s,
                    "SELECT * FROM org_payroll WHERE org=:org AND period=:period ORDER BY employee",
                    period=period,
                ),
            )

    @api.post("/api/attendance")
    def mark(doc: Attendance, request: Request):
        with access.authorized(request, "payroll", True) as (s, u):
            return attendance(s, u, doc)

    @api.post("/api/payroll", status_code=201)
    def pay(doc: Wages, request: Request):
        with access.authorized(request, "payroll", True) as (s, u):
            return payroll(s, u, doc)

    @api.post("/api/payroll/paid")
    def paid(doc: PayKey, request: Request):
        with access.authorized(request, "payroll", True) as (s, u):
            lock(s)
            n = run(
                s,
                """UPDATE org_payroll SET paid=:day WHERE org=:org AND employee=:employee
                AND period=:period AND paid IS NULL""",
                **doc.model_dump(),
                day=business_day().isoformat(),
            ).rowcount
            if n != 1:
                raise Conflict("Pay record is missing or already paid.")
            access.event(
                s, u, "Salary payment recorded", doc.employee + " / " + doc.period
            )
            return {"ok": True}

    @api.get("/api/profit")
    def profit(request: Request, period: Period):
        with access.authorized(request, "finance") as (s, u):
            return dict(
                **report(s, period),
                items=rows(
                    s,
                    """SELECT id,dated,category,note,amount FROM org_expenses
              WHERE org=:org AND dated LIKE :day ORDER BY dated DESC,id""",
                    day=period + "-%",
                ),
            )

    @api.post("/api/expenses", status_code=201)
    def add_expense(doc: Expense, request: Request):
        with access.authorized(request, "finance", True) as (s, u):
            if not doc.amount or doc.dated > business_day():
                raise Conflict("Use a positive amount and a date no later than today.")
            run(
                s,
                "INSERT INTO org_expenses VALUES(:org,:id,:dated,:category,:note,:amount,:login)",
                **doc.model_dump(mode="json"),
                login=u["login"],
            )
            access.event(s, u, "Expense recorded", doc.id)
            return {"id": doc.id}
