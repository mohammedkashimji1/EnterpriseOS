"""CI-only smoke checks against disposable data. No development DB is opened."""

import json
import os
import secrets
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from playwright.sync_api import expect, sync_playwright

from backend.app import make_app
from tests.interactive_preview import check_demo


def button(page, label):
    return page.get_by_role("button", name=label, exact=True)


def offline(page):
    page.goto(Path("EnterpriseOS-Preview.html").resolve().as_uri())
    page.locator(".catalogue-guide summary").click()
    expect(page.locator(".catalogue-guide ol")).to_contain_text("Start-EnterpriseOS.cmd")
    page.locator(".catalogue-guide summary").click()
    button(page, "Production orders").click()
    expect(page.locator(".stats").get_by_text("190", exact=True)).to_be_visible()
    button(page, "Reserve parts").click()
    expect(page.locator(".stats").get_by_text("180", exact=True)).to_be_visible()
    button(page, "Complete").click()
    button(page, "Complete build").click()
    button(page, "Inventory").click()
    wheel = page.get_by_role("row").filter(has_text="WHL-05")
    expect(wheel.get_by_role("cell").nth(2)).to_have_text("900")
    button(page, "Production orders").click()
    button(page, "Reverse").click()
    page.get_by_label("Reason", exact=True).fill("Demo correction")
    button(page, "Reverse completion").click()
    expect(page.locator(".stats").get_by_text("190", exact=True)).to_be_visible()
    button(page, "Suppliers").click()
    expect(page.get_by_text("Supplier performance", exact=True)).to_be_visible()


def signed_in(page, url, setup):
    page.goto(url)
    page.get_by_label("Full name").fill("Demo Owner")
    page.get_by_label("Company name").fill("Aero Works")
    page.get_by_label("Username").fill("demo.test")
    page.get_by_label("Owner setup code").fill(setup)
    password = secrets.token_urlsafe(20)
    page.get_by_label("Choose a password").fill(password)
    button(page, "Create owner account").click()
    button(page, "Backups").click()
    page.get_by_label("Confirm password for backup key").fill(password)
    button(page, "Show backup key").click()
    expect(button(page, "Hide backup key")).to_be_visible()
    button(page, "Hide backup key").click()
    button(page, "Workspace").click()
    page.get_by_label("Confirm password for recovery").fill(password)
    button(page, "Generate recovery code").click()
    code = page.locator(".protection code").inner_text()
    button(page, "Hide recovery code").click()
    button(page, "Sign out").first.click()
    button(page, "Recover owner account").click()
    page.get_by_label("Username").fill("demo.test")
    page.get_by_label("Owner recovery code").fill(code)
    new_password = secrets.token_urlsafe(20)
    page.get_by_label("Choose a password").fill(new_password)
    button(page, "Reset owner password").click()
    expect(page.get_by_text("Password reset.", exact=False)).to_be_visible()
    page.get_by_label("Username").fill("demo.test")
    page.get_by_label("Password", exact=True).fill(new_password)
    button(page, "Sign in").click()
    button(page, "Build planner").click()
    page.get_by_label("Production target").fill("10")
    button(page, "Prepare production order").click()
    page.get_by_placeholder("MO-1001").fill("MO-1100")
    button(page, "Reserve parts").click()
    button(page, "Complete").click()
    button(page, "Complete build").click()
    button(page, "Reverse").wait_for()
    button(page, "Inventory").click()
    wheel = page.get_by_role("row").filter(has_text="WHL-05")
    expect(wheel.get_by_role("cell").nth(2)).to_have_text("900")
    button(page, "Finished goods").click()
    button(page, "Add costs").click()
    page.get_by_label("Labour (₹)").fill("1500")
    page.get_by_label("Overhead (₹)").fill("500")
    page.get_by_label("Cost note").fill("Assembly and power")
    button(page, "Save batch costs").click()
    expect(page.locator(".stats").get_by_text("₹48,050", exact=True)).to_be_visible()
    page.reload()
    button(page, "Finished goods").click()
    expect(page.get_by_text("₹4,805", exact=True)).to_be_visible()
    button(page, "Supplier returns").click()
    button(page, "New return").click()
    page.get_by_label("Receipt lot").select_option(
        label="GRN-1037 · FIX-12 · Sora Hardware"
    )
    page.get_by_label("Return number").fill("RT-1001")
    page.get_by_label("Units to return").fill("5")
    page.get_by_label("Reason for return").fill("Damaged in transit")
    button(page, "Record return").click()
    expect(page.get_by_text("Awaiting posting", exact=True)).to_be_visible()
    button(page, "Purchase journal").click()
    button(page, "Review posting").click()
    button(page, "Confirm posting").click()
    expect(page.get_by_text("Balanced", exact=True)).to_be_visible()
    button(page, "Reverse").wait_for()
    button(page, "Supplier returns").click()
    button(page, "Post credit").click()
    page.get_by_label("Credit note number").fill("CN-1001")
    button(page, "Confirm credit").click()
    expect(page.get_by_text("Credited", exact=True)).to_be_visible()
    button(page, "Reconciliation").click()
    expect(page.get_by_text("Stock accounted for", exact=True)).to_be_visible()
    button(page, "Needs review").click()
    expect(
        page.get_by_role("row")
        .filter(has_text="PO-1037")
        .get_by_text("Matched", exact=True)
    ).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 844})
    for view in ("Reconciliation", "Finished goods", "Supplier returns"):
        button(page, view).click()
        expect(page.locator(".register .stats")).to_be_visible()
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        ), view
    page.set_viewport_size({"width": 1280, "height": 800})
    button(page, "Reverse credit").click()
    page.get_by_label("Correction reason").fill("Entry error")
    button(page, "Confirm reverse credit").click()
    button(page, "Void return").click()
    page.get_by_label("Correction reason").fill("Entry error")
    with page.expect_response("**/api/returns/RT-1001/void") as response:
        button(page, "Confirm void").click()
    assert response.value.ok, response.value.status
    expect(page.get_by_text("Voided", exact=True)).to_be_visible()
    button(page, "Production orders").click()
    button(page, "Reverse").click()
    page.get_by_label("Reason", exact=True).fill("Recording error")
    button(page, "Reverse completion").click()
    expect(page.locator(".op-row").get_by_text("Reversed", exact=True)).to_be_visible()
    button(page, "Suppliers").click()
    expect(page.get_by_text("Delivery performance", exact=True)).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.get_by_text("Delivery history", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    check_delivery_history(page)


def check_delivery_history(page):
    from backend.delivery_history import HEADER

    button(page, "Check delivery history").click()
    dialog = page.get_by_role("dialog", name="Check delivery history")
    with page.expect_download() as download:
        dialog.get_by_role("link", name="Download delivery CSV template").click()
    template = download.value.path().read_text(encoding="utf-8-sig").strip()
    assert template.split(",") == HEADER
    results = dialog.get_by_role("region", name="Delivery check results")
    button(page, "Check company orders").click()
    expect(results).to_contain_text("Company results")
    expect(results).to_contain_text("open or partial")
    assert dialog.evaluate("d=>d.scrollWidth<=d.clientWidth")

    def summary(source):
        with page.expect_download() as report:
            button(page, "Download summary").click()
        assert report.value.suggested_filename.startswith("delivery-review-" + source + "-")
        raw = report.value.path().read_text(encoding="utf-8")
        assert "PO-" not in raw and "price" not in raw and "order_id" not in raw
        data = json.loads(raw)
        assert data["source"] == source
        return data

    company = summary("company")
    assert company["company"] and company["orders"] + sum(company["excluded"].values()) > 0
    button(page, "Try 60 example orders").click()
    expect(results).to_contain_text("60 completed orders")
    expect(results).to_contain_text("Allow 3 days extra")
    expect(results).to_contain_text("Use promised date")
    expect(results).to_contain_text("Last 10 checks")
    sample = summary("example")
    assert sample["orders"] == 60 and "company" not in sample
    assert dialog.evaluate("d=>d.scrollWidth<=d.clientWidth")

    def load_csv(rows):
        dialog.get_by_label("Delivery history CSV").set_input_files({
            "name": "history.csv", "mimeType": "text/csv",
            "buffer": (template + "\n" + rows).encode(),
        })

    row = "S-1,Small supplier,2024-01-01,2024-01-05,2024-01-03,2024-01-04"
    load_csv(row + "\n" + row)
    expect(dialog.get_by_role("alert")).to_contain_text("Row 3 repeats")
    expect(results).to_have_count(0)
    load_csv(row)
    expect(results).to_contain_text("Small supplier")
    expect(results).to_contain_text("More history needed")
    assert summary("file")["orders"] == 1
    load_csv("\n".join(row.replace("S-1,Small supplier", f"S-{i},Supplier {i:02}") for i in range(31)))
    expect(results).to_contain_text("31 completed orders")
    results.get_by_role("button", name="Show more suppliers", exact=False).click()
    expect(results).to_contain_text("Supplier 30")
    results.get_by_label("Find supplier").fill("Supplier 30")
    expect(results.get_by_role("article")).to_have_count(1)
    assert len(summary("file")["suppliers"]) == 31
    button(page, "Close").click()
    button(page, "Check delivery history").click()
    expect(results).to_have_count(0)
    button(page, "Close").click()
    print("Mobile company review, summary downloads, search, examples and CSV validation passed")


def office(page):
    from datetime import timedelta

    from backend.service import business_day

    button(page, "Contacts").click()
    button(page, "Set up seller").click()
    page.get_by_label("Billing address").fill("1 Demo Street")
    page.get_by_label("GSTIN", exact=True).fill("29ABCDE1234F1Z5")
    page.get_by_label("State code and name").fill("29 Karnataka")
    button(page, "Save contact").click()
    button(page, "Edit seller").wait_for()
    button(page, "Add contact").click()
    page.get_by_label("Business name").fill("Demo buyer")
    page.get_by_label("Billing address").fill("2 Demo Street")
    page.get_by_label("State code and name").fill("29 Karnataka")
    button(page, "Save contact").click()
    expect(page.get_by_text("Demo buyer", exact=True)).to_be_visible()
    button(page, "Sales orders").click()
    button(page, "New sales order").click()
    page.get_by_label("Sales order number").fill("SO-901")
    page.get_by_label("Customer name").fill("Demo buyer")
    button(page, "Book order").click()
    expect(page.locator("td .tag").first).to_have_text("Booked")
    button(page, "GST invoices").click()
    button(page, "New invoice").click()
    page.get_by_label("HSN code").fill("9403")
    page.get_by_label("GST rate (%)").fill("18")
    page.get_by_label("Verified unit cost").fill("1700")
    button(page, "Record invoice").click()
    expect(page.locator("td").get_by_text("Unpaid", exact=True)).to_be_visible()
    button(page, "Record payment").click()
    page.get_by_label("Payment reference").fill("PAY-901")
    page.get_by_label("Amount received").fill("950")
    button(page, "Save payment").click()
    expect(page.get_by_text("Partial", exact=True)).to_be_visible()
    page.locator("td button.link").first.click()
    expect(page.locator(".invoice")).to_contain_text("₹2,000")
    page.emulate_media(media="print")
    expect(page.locator(".invoice")).to_be_visible()
    expect(page.locator(".invoice")).to_contain_text("Demo buyer")
    expect(page.locator(".stats")).to_be_hidden()
    assert page.pdf(format="A4").startswith(b"%PDF")
    page.emulate_media(media="screen")
    button(page, "Close").click()
    with page.expect_download() as pending:
        button(page, "Export GST CSV").click()
    download = pending.value
    assert download.suggested_filename.startswith("GST-sales-")
    csv_text = download.path().read_text(encoding="utf-8-sig")
    assert '"Demo buyer"' in csv_text and '"2950.00"' in csv_text
    button(page, "Profit & loss").click()
    button(page, "Add expense").click()
    page.get_by_label("Expense reference").fill("E-901")
    page.get_by_label("Category").fill("Utilities")
    page.get_by_label("Expense note").fill("Office")
    page.get_by_label("Expense amount").fill("200")
    button(page, "Save expense").click()
    expect(page.locator(".stats").get_by_text("₹600", exact=True)).to_be_visible()
    button(page, "Attendance & pay").click()
    previous = (business_day().replace(day=1) - timedelta(days=1)).isoformat()[:7]
    page.locator("input[type=month]:visible").fill(previous)
    button(page, "Mark attendance").click()
    button(page, "Save attendance").click()
    expect(page.get_by_text("Present", exact=True)).to_be_visible()
    button(page, "Review payroll").click()
    page.get_by_label("Daily pay").fill("500")
    page.get_by_label("Deduction rate").fill("10")
    button(page, "Finalise payroll").click()
    expect(page.locator(".stats")).to_contain_text("₹500")
    expect(page.locator(".stats")).to_contain_text("₹450")
    button(page, "Ask AI").click()
    page.get_by_label("Business question").fill("Which invoices are unpaid?")
    button(page, "Send question").click()
    expect(page.locator(".reply")).to_contain_text("2,000.00")
    button(page, "Close assistant").click()
    button(page, "Ask EnterpriseOS").click()
    button(page, "More questions ↓").click()
    button(page, "Which invoices are unpaid?").click()
    expect(page.locator(".reply")).to_contain_text("2,000.00")
    button(page, "GST invoices").click()
    page.locator("td button.link").first.click()
    button(page, "Reverse payment").click()
    page.get_by_label("Reason for reversal").fill("Incorrect payment reference")
    button(page, "Confirm reversal").click()
    expect(page.locator("td").get_by_text("Unpaid", exact=True)).to_be_visible()
    button(page, "Backups").click()
    button(page, "Back up now").click()
    button(page, "Create snapshot").click()
    page.set_viewport_size({"width": 390, "height": 844})
    button(page, "Verify snapshot").click()
    expect(page.get_by_text("Snapshot verified", exact=True)).to_be_visible()
    expect(page.locator(".office .count-log")).to_contain_text("Second shop is included")
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    print("Owner verified a saved backup from the mobile dashboard")
    button(page, "Recovery steps").click()
    expect(page.locator(".office code")).to_contain_text("backend.recovery manual-")
    page.set_viewport_size({"width": 390, "height": 844})
    for label in (
        "GST invoices",
        "Attendance & pay",
        "Profit & loss",
        "Contacts",
        "Backups",
        "Ask EnterpriseOS",
    ):
        button(page, label).click()
        expect(page.locator(".office").first).to_be_visible()
        assert page.evaluate(
            "document.documentElement.scrollWidth<=window.innerWidth"
        ), label
    page.set_viewport_size({"width": 1280, "height": 820})
    print("Office workflows passed")


def fulfilment(page):
    button(page, "Products").click()
    button(page, "Add product").click()
    page.get_by_label("SKU", exact=True).fill("SEAT-8")
    page.get_by_label("Product name").fill("Workshop stool")
    page.get_by_label("Opening quantity").fill("6")
    page.get_by_label("Selling price per unit").fill("1000")
    button(page, "Save product").click()
    expect(page.get_by_text("Workshop stool", exact=True)).to_be_visible()
    button(page, "Sales orders").click()
    button(page, "New sales order").click()
    page.get_by_label("Sales order number").fill("SO-903")
    page.get_by_label("Customer name").fill("Another customer")
    button(page, "Book order").click()
    expect(page.get_by_text("SO-903", exact=True)).to_be_visible()
    button(page, "New sales order").click()
    page.get_by_label("Sales order number").fill("SO-902")
    page.get_by_label("Customer name").fill("Demo buyer")
    button(page, "Add product line").click()
    page.get_by_label("Order quantity").nth(1).fill("2")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.locator("dialog[open]").evaluate("d=>d.scrollWidth<=d.clientWidth")
    button(page, "Book order").click()
    row = page.get_by_role("row").filter(has_text="SO-902")
    expect(row).to_contain_text("SEAT-8")
    row.get_by_role("button", name="Dispatch", exact=True).click()
    page.get_by_label("Dispatch SEAT-8", exact=True).fill("0")
    button(page, "Confirm dispatch").click()
    expect(row.locator(".tag")).to_have_text("Partial")
    row.get_by_role("button", name="Record return").click()
    page.get_by_label("Return DESK-7", exact=True).fill("1")
    page.get_by_label("Return reason").fill("Box unopened")
    button(page, "Confirm return").click()
    expect(row).to_contain_text("Goods returned")
    row.get_by_role("button", name="Dispatch", exact=True).click()
    button(page, "Confirm dispatch").click()
    expect(row.locator(".tag")).to_have_text("Dispatched")
    button(page, "GST invoices").click()
    button(page, "New invoice").click()
    sale = page.locator('dialog select[name="sale"]')
    sale.select_option("SO-903")
    page.get_by_label("Delivery address").fill("A different address")
    page.locator('dialog select[name="reverse"]').select_option("yes")
    sale.select_option("SO-902")
    expect(page.get_by_label("Delivery address")).to_have_value("")
    expect(page.locator('dialog select[name="reverse"]')).to_have_value("no")
    for i, rate in enumerate(("18", "5")):
        page.get_by_label("HSN code").nth(i).fill("9403")
        page.get_by_label("GST rate (%)").nth(i).fill(rate)
        page.get_by_label("Verified unit cost").nth(i).fill("500")
    assert page.locator("dialog[open]").evaluate("d=>d.scrollWidth<=d.clientWidth")
    button(page, "Record invoice").click()
    invoice = page.get_by_role("row").filter(has_text="SO-902")
    expect(invoice).to_contain_text("₹5,050")
    page.set_viewport_size({"width": 1280, "height": 820})
    invoice.get_by_role("button", name="Record payment").click()
    page.get_by_label("Payment reference").fill("PAY-902")
    button(page, "Save payment").click()
    expect(invoice).to_contain_text("Paid")
    button(page, "Review credit").click()
    button(page, "Issue credit note").click()
    expect(invoice).to_contain_text("Refund due")
    invoice.locator(".credit-link").click()
    expect(page.locator(".invoice")).to_contain_text("₹2,950")
    page.emulate_media(media="print")
    expect(page.locator(".invoice")).to_be_visible()
    assert page.pdf(format="A4").startswith(b"%PDF")
    page.emulate_media(media="screen")
    button(page, "Close").click()
    invoice.get_by_role("button", name="Record refund").click()
    page.get_by_label("Refund reference").fill("RF-902")
    button(page, "Save refund").click()
    expect(invoice).to_contain_text("Settled")
    with page.expect_download() as pending:
        button(page, "Export GST CSV").click()
    csv_text = pending.value.path().read_text(encoding="utf-8-sig")
    assert '"Credit note"' in csv_text and '"-2950.00"' in csv_text
    print("Multi-product dispatch, return, credit and refund passed")


def own_catalogue(page):
    import sqlite3

    page.set_viewport_size({"width": 1280, "height": 820})
    button(page, "Workspace").click()
    page.get_by_label("New company").fill("Practice shop")
    page.locator("select[name=examples]").select_option("yes")
    button(page, "Create company").click()
    expect(page.get_by_role("note").filter(has_text="Training company")).to_be_visible()
    button(page, "Products").click()
    button(page, "Upload catalogue").click()
    expect(page.locator("dialog[open]")).to_contain_text("Training company")
    button(page, "Close").click()
    button(page, "Workspace").click()
    expect(page.locator("select[name=id]")).to_contain_text("Practice shop · Training")
    page.get_by_label("New company").fill("Independent shop")
    expect(page.locator("select[name=examples]")).to_have_value("no")
    button(page, "Create company").click()
    expect(button(page, "Add or import products")).to_be_visible()
    expect(page.locator(".training-flag")).to_have_count(0)
    checklist = page.locator(".setup-review")
    checklist.locator("summary").click()
    expect(checklist).to_contain_text("Add products or upload your catalogue")
    checklist.get_by_role("button", name="Product catalogue", exact=False).click()
    expect(page.get_by_text("0 of 0 products", exact=False)).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 844})
    products = [("catalogue.json", "Brass", b'{"products":[{"sku":"BRS","name":"Brass","kind":"Component","opening":5,"unit_cost":50}]}')]
    products.append(("finished.json", "Zinc tray", json.dumps([dict(
        sku="007", name="Zinc tray", kind="Finished", price="100.50", minimum=2,
        description="Small, polished", category="Dining", unit="pcs", opening=1,
    )]).encode()))
    if hasattr(sqlite3.Connection, "serialize"):
        conn = sqlite3.connect(":memory:")
        try:
            conn.execute("CREATE TABLE products(sku TEXT, name TEXT, kind TEXT)")
            conn.execute("INSERT INTO products VALUES('FAB','Fabric','Component')")
            conn.commit()
            products.append(("catalogue.db", "Fabric", conn.serialize()))
        finally:
            conn.close()
    for filename, name, data in products:
        button(page, "Upload catalogue").click()
        page.locator("input[type=file]").set_input_files({
            "name": filename, "mimeType": "application/octet-stream", "buffer": data,
        })
        expect(page.locator(".product-preview")).to_contain_text(name)
        expect(page.locator("dialog[open]")).to_contain_text("Independent shop")
        assert page.locator("dialog[open]").evaluate("d=>d.scrollWidth<=d.clientWidth")
        page.locator("input[name=reviewed]").check()
        button(page, "Import products").click()
        expect(page.get_by_text(name, exact=True)).to_be_visible()
    page.reload()
    checklist.locator("summary").click()
    expect(checklist).to_contain_text(f"{len(products)} products")
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    button(page, "Products").click()
    for _, name, _ in products:
        expect(page.get_by_text(name, exact=True)).to_be_visible()
    page.get_by_placeholder("Search products or SKUs").fill("Brass")
    button(page, "Export catalogue").click()
    assert page.locator("dialog[open]").evaluate("d=>d.scrollWidth<=d.clientWidth")
    with page.expect_download() as download:
        page.get_by_role("link", name="Download JSON").click()
    payload = download.value.path().read_bytes()
    exported = {p["sku"]: p for p in json.loads(payload)}
    assert len(exported) == len(products)
    assert exported["007"]["price_inr"] == "100.50"
    assert exported["007"]["description"] == "Small, polished"
    assert "price_inr" not in exported["BRS"]
    allowed = {"sku", "name", "unit", "kind", "category", "description", "minimum", "price_inr"}
    assert all(set(p) <= allowed for p in exported.values())
    button(page, "Done").click()
    page.set_viewport_size({"width": 1280, "height": 820})
    button(page, "Workspace").click()
    page.get_by_label("New company").fill("Second shop")
    button(page, "Create company").click()
    button(page, "Add or import products").click()
    button(page, "Upload catalogue").click()
    page.locator("input[type=file]").set_input_files({
        "name": "products.json", "mimeType": "application/json", "buffer": payload,
    })
    expect(page.locator(".product-preview")).to_contain_text("Zinc tray")
    page.locator("input[name=reviewed]").check()
    button(page, "Import products").click()
    for product in exported.values():
        row = page.get_by_role("row").filter(has_text=product["name"])
        expect(row.get_by_role("cell").nth(2)).to_have_text("0")
    print("Empty company, mobile uploads and catalogue transfer without balances passed")


def delivery_billing(page):
    button(page, "Sales orders").click()
    button(page, "New sales order").click()
    page.get_by_label("Sales order number").fill("SO-904")
    page.get_by_label("Customer name").fill("Demo buyer")
    page.locator('dialog select[name="sku"]').select_option("SEAT-8")
    page.get_by_label("Order quantity").fill("2")
    button(page, "Book order").click()
    row = page.get_by_role("row").filter(has_text="SO-904")
    for reference in ("DSP-A", "DSP-B"):
        row.get_by_role("button", name="Dispatch", exact=True).click()
        page.get_by_label("Dispatch reference").fill(reference)
        page.get_by_label("Dispatch SEAT-8", exact=True).fill("1")
        button(page, "Confirm dispatch").click()
        expect(row.locator(".tag")).to_have_text("Partial" if reference=="DSP-A" else "Dispatched")
    row.get_by_role("button", name="Record return").click()
    page.locator("dialog select[name=dispatch]").select_option("DSP-B")
    page.locator("dialog select[name=condition]").select_option("hold")
    page.get_by_label("Return SEAT-8", exact=True).fill("1")
    page.get_by_label("Return reason").fill("Inspect upholstery")
    button(page, "Confirm return").click()
    button(page, "Inspect return").click()
    page.locator("dialog select[name=decision]").select_option("Damaged")
    page.get_by_label("Inspection note").fill("Torn cover")
    button(page, "Save inspection").click()
    expect(button(page, "Inspect return")).to_have_count(0)
    button(page, "GST invoices").click()
    for reference in ("DSP-A", "DSP-B"):
        button(page, "New invoice").click()
        page.locator("dialog select[name=sale]").select_option("SO-904")
        page.locator("dialog select[name=dispatch]").select_option(reference)
        page.get_by_label("HSN code").fill("9403")
        page.get_by_label("GST rate (%)").fill("5")
        page.get_by_label("Verified unit cost").fill("450")
        button(page, "Record invoice").click()
        expect(page.get_by_role("row").filter(has_text=reference)).to_contain_text("₹1,050")
    button(page, "Review credit").click()
    expect(page.locator("dialog[open]")).to_contain_text("Damaged items")
    button(page, "Issue credit note").click()
    expect(page.get_by_role("row").filter(has_text="DSP-B")).to_contain_text("Settled")
    expect(page.get_by_role("row").filter(has_text="DSP-A")).to_contain_text("Unpaid")
    button(page, "Dashboard").click()
    page.get_by_role("button", name="Damaged units awaiting action").click()
    button(page, "Record outcome").click()
    page.get_by_label("Outcome reference").fill("FIX-904")
    page.get_by_label("Units processed").fill("1")
    page.locator("dialog select[name=outcome]").select_option("Repaired")
    page.get_by_label("Outcome note").fill("Replaced seat cover")
    button(page, "Save outcome").click()
    expect(button(page, "Record outcome")).to_have_count(0)
    row.locator(".move-log summary").click()
    expect(row.locator(".move-log")).to_contain_text("Replaced seat cover")
    print("Shipment billing, inspection and repair history passed")


def commerce(page):
    from backend.catalog import HEADER

    page.set_viewport_size({"width": 1280, "height": 820})
    button(page, "Products").click()
    button(page, "Add product").click()
    page.get_by_label("SKU", exact=True).fill("desk-7")
    page.get_by_label("Product name").fill("Oak desk")
    page.get_by_label("Opening quantity").fill("3")
    page.get_by_label("Selling price per unit").fill("2500")
    page.get_by_label("Minimum stock").fill("2")
    button(page, "Save product").click()
    expect(page.get_by_text("Oak desk", exact=True)).to_be_visible()
    button(page, "Upload catalogue").click()
    with page.expect_download() as download:
        page.get_by_role("link", name="Download blank CSV template").click()
    assert download.value.path().read_text(encoding="utf-8-sig").strip() == HEADER
    page.locator("input[type=file]").set_input_files(
        {
            "name": "items.csv",
            "mimeType": "text/csv",
            "buffer": (HEADER + "\nWD,Wood,Component,pcs,Materials,,4,200,,1").encode(),
        }
    )
    page.locator("input[name=reviewed]").check()
    button(page, "Import products").click()
    expect(page.get_by_text("Wood", exact=True)).to_be_visible()
    part = page.get_by_role("row").filter(has_text="Oak desk")
    part.get_by_role("button", name="Count stock").click()
    page.get_by_label("Count reference").fill("SC-42")
    page.get_by_label("Physical quantity").fill("4")
    page.get_by_label("Reason for correction").fill("Year end recount")
    button(page, "Save correction").click()
    expect(part.get_by_role("cell").nth(2)).to_have_text("4")
    part.get_by_role("button", name="Count stock").click()
    expect(page.locator(".count-log")).to_contain_text("Year end recount")
    button(page, "Close").click()
    office(page)
    fulfilment(page)
    delivery_billing(page)
    button(page, "Employees").click()
    page.get_by_text("Review role permissions", exact=True).click()
    review = page.locator(".role-review")
    expect(review).to_contain_text("Book sales and view selling prices")
    review.get_by_role("combobox", name="Review role", exact=True).select_option("factory")
    expect(review.get_by_role("combobox")).to_have_value("factory")
    expect(review).to_contain_text("Dispatch orders")
    expect(review).not_to_contain_text("Manage attendance and payroll")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    page.set_viewport_size({"width": 1280, "height": 820})
    page.get_by_text("Review role permissions", exact=True).click()
    print("Employee permission review passed")
    invitations = {}
    # Test actual sidebar visibility for every staff role after activation and a fresh sign-in.
    views = {
        "sales": {"Sales orders"},
        "factory": {"Sales orders", "Build planner", "Suppliers", "Deliveries"},
        "warehouse": {"Sales orders", "Suppliers", "Deliveries"},
        "engineer": {"Build planner"},
        "accountant": {"Sales orders", "Suppliers", "Profit & loss", "Attendance & pay"},
        "admin": {"Sales orders", "Suppliers", "Build planner", "Deliveries", "Profit & loss",
                  "Attendance & pay", "Employees"},
    }
    for role in views:
        page.get_by_label("Full name").fill("Test " + role)
        page.get_by_label("Username").fill(role)
        page.locator("select[name=role]").first.select_option(role)
        button(page, "Create activation code").click()
        invitations[role] = page.locator(".warning code").inner_text()
        button(page, "Hide code").click()
    button(page, "Sign out").click()
    for role, permitted in views.items():
        button(page, "I have an activation code").click()
        page.get_by_label("Username").fill(role)
        page.locator("input[name=code]").fill(invitations[role])
        password = secrets.token_urlsafe(20)
        page.locator("input[name=password]").fill(password)
        button(page, "Activate account").click()
        button(page, "Sign out").click()
        page.locator("select[name=role]").select_option(role)
        page.get_by_label("Username").fill(role)
        page.locator("input[name=password]").fill(password)
        button(page, "Sign in").click()
        expect(button(page, "Dashboard")).to_be_visible()
        expect(page.locator(".setup-review")).to_have_count(0)
        for label in set.union(*views.values()) | {"Backups"}:
            expect(page.locator("nav").get_by_role("button", name=label, exact=True)).to_have_count(
                int(label in permitted)
            )
        if role == "sales":
            button(page, "Sales orders").click()
            button(page, "New sales order").click()
            page.get_by_label("Sales order number").fill("SO-200")
            page.get_by_label("Customer name").fill("Test customer")
            button(page, "Book order").click()
            expect(page.locator("td .tag").first).to_have_text("Booked")
            expect(button(page, "Dispatch")).to_have_count(0)
        elif role == "factory":
            button(page, "Suppliers").click()
            expect(page.get_by_text("Delivery performance", exact=True)).to_be_visible()
            expect(button(page, "Check delivery history")).to_have_count(0)
            button(page, "Sales orders").click()
            expect(page.get_by_text("Order value", exact=True)).to_have_count(0)
            page.get_by_role("row").filter(has_text="SO-200").get_by_role(
                "button", name="Dispatch", exact=True
            ).click()
            button(page, "Confirm dispatch").click()
            expect(
                page.get_by_role("row").filter(has_text="SO-200").locator(".tag")
            ).to_have_text("Dispatched")
        page.set_viewport_size({"width": 390, "height": 844})
        button(page, "Products").click()
        expect(button(page, "Upload catalogue")).to_have_count(int(role == "admin"))
        if role != "admin":
            expect(button(page, "Export catalogue")).to_have_count(0)
        focus = {"engineer": "Build planner", "warehouse": "Deliveries",
                 "accountant": "Profit & loss", "admin": "Employees"}.get(role, "Sales orders")
        for view in (focus, "Products", "Dashboard"):
            button(page, view).click()
            expect(page.get_by_role("heading", level=1, name=view, exact=True)).to_be_visible()
            assert page.evaluate(
                "document.documentElement.scrollWidth<=window.innerWidth"
            ), view
        page.set_viewport_size({"width": 1280, "height": 820})
        button(page, "Sign out").click()
    print("All seven roles passed sign-in, navigation, company access and mobile checks")


def main():
    if not os.environ.get("CI"):
        raise RuntimeError("Run this check in a disposable CI checkout.")
    subprocess.run(["node", "--test", "tests/agent.test.mjs"], check=True)
    with (
        TemporaryDirectory() as directory,
        socket.socket() as sock,
        sync_playwright() as p,
    ):
        key = secrets.token_urlsafe(24)
        app = make_app(
            "sqlite:///" + (Path(directory) / "test.db").as_posix(),
            demo=True,
            setup_key=key,
        )
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            deadline = time.monotonic() + 12
            while not server.started:
                if time.monotonic() > deadline:
                    raise RuntimeError("Test server did not start")
                time.sleep(0.05)
            app.state.backup_folder = Path(directory) / "isolated-backups"
            browser = p.chromium.launch(executable_path=shutil.which("google-chrome"))
            check_demo(browser)
            page = browser.new_page()
            page.set_default_timeout(8000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            offline(page)
            print("Offline manufacturing workflow passed")
            signed_in(page, "http://127.0.0.1:" + str(sock.getsockname()[1]), key)
            own_catalogue(page)
            commerce(page)
            assert not errors, errors
            print(
                "Authenticated production, inventory, reversal and supplier views passed"
            )
            browser.close()
        finally:
            server.should_exit = True
            thread.join(5)


if __name__ == "__main__":
    main()
