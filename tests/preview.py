"""Render release previews from a fresh, fictional company on local CI only."""
import base64
import json
import os
import secrets
import shutil
import socket
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from playwright.sync_api import expect, sync_playwright

from backend.app import make_app
from backend.catalog import HEADER
from tests.browser_smoke import button

OUT = Path("gallery")


def render(page, url, setup):
    images = {}
    def capture(label):
        page.evaluate("document.fonts.ready.then(() => window.scrollTo(0,0))")
        assert not any(page.locator("input[type=password]").evaluate_all("els => els.map(e => e.value.length > 0)"))
        assert not page.locator(".protection code, .protection pre").count()
        assert setup not in page.locator("body").inner_text()
        assert password not in page.locator("body").inner_text()
        pic = page.screenshot(type="jpeg", quality=78, animations="disabled", full_page=True)
        images[label] = "data:image/jpeg;base64," + base64.b64encode(pic).decode("ascii")

    page.set_viewport_size({"width": 1440, "height": 1040})
    page.goto(url)
    page.get_by_label("Full name").fill("Demo Owner")
    page.get_by_label("Company name").fill("Aero Works")
    page.get_by_label("Username").fill("demo.test")
    page.get_by_label("Owner setup code").fill(setup)
    password = secrets.token_urlsafe(20)
    page.get_by_label("Choose a password").fill(password)
    button(page, "Create owner account").click()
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

    capture("Finished goods")
    button(page, "Contacts").click()
    button(page, "Set up seller").click()
    page.get_by_label("Billing address").fill("1 Demo Street")
    page.get_by_label("GSTIN", exact=True).fill("29ABCDE1234F1Z5")
    page.get_by_label("State code and name").fill("29 Karnataka")
    button(page, "Save contact").click()
    button(page, "Edit seller").wait_for()
    button(page, "Add contact").click()
    page.get_by_label("Business name").fill("Orbit Interiors")
    page.get_by_label("Billing address").fill("2 Demo Street")
    page.get_by_label("State code and name").fill("29 Karnataka")
    button(page, "Save contact").click()
    expect(page.get_by_text("Orbit Interiors", exact=True)).to_be_visible()

    button(page, "Products").click()
    button(page, "Upload catalogue").click()
    csv = HEADER + """
DSK-01,Oak writing desk,Finished,pcs,Office,Natural finish,15,,12500,5
STL-02,Studio stool,Finished,pcs,Studio,Graphite,26,,3450,8
SHF-04,Wall shelf,Finished,pcs,Storage,Walnut,6,,4250,8
ASH-01,Ash board,Component,pcs,Wood,Planed,34,850,,12"""
    page.locator("input[type=file]").set_input_files(
        {"name":"catalogue.csv", "mimeType":"text/csv", "buffer":csv.encode()}
    )
    expect(page.locator(".product-preview")).to_contain_text("Oak writing desk")
    page.locator("input[name=reviewed]").check()
    capture("Upload catalogue")
    button(page, "Import products").click()
    expect(page.get_by_text("Oak writing desk", exact=True)).to_be_visible()
    button(page, "Sales orders").click()
    button(page, "New sales order").click()
    page.get_by_label("Sales order number").fill("SO-2104")
    page.get_by_label("Customer name").fill("Orbit Interiors")
    page.locator('dialog select[name=sku]').select_option("DSK-01")
    page.get_by_label("Order quantity").fill("12")
    button(page, "Add product line").click()
    page.locator('dialog select[name=sku]').nth(1).select_option("STL-02")
    page.get_by_label("Order quantity").nth(1).fill("18")
    capture("New sales order")
    button(page, "Book order").click()
    order = page.get_by_role("row").filter(has_text="SO-2104")
    order.get_by_role("button", name="Dispatch", exact=True).click()
    page.get_by_label("Dispatch reference").fill("DSP-205")
    page.get_by_label("Dispatch DSK-01", exact=True).fill("8")
    page.get_by_label("Dispatch STL-02", exact=True).fill("0")
    capture("Partial dispatch")
    button(page, "Confirm dispatch").click()
    expect(order.locator(".tag")).to_have_text("Partial")
    button(page, "GST invoices").click()
    button(page, "New invoice").click()
    page.locator("dialog select[name=dispatch]").select_option("DSP-205")
    page.get_by_label("HSN code").fill("9403")
    page.get_by_label("GST rate (%)").fill("18")
    page.get_by_label("Verified unit cost").fill("8400")
    capture("Create invoice")
    button(page, "Record invoice").click()
    expect(page.get_by_role("row").filter(has_text="DSP-205")).to_contain_text("Unpaid")
    capture("GST invoices")
    button(page, "Sales orders").click()
    order.get_by_role("button", name="Record return").click()
    page.locator("dialog select[name=condition]").select_option("hold")
    page.get_by_label("Return reference").fill("RET-101")
    page.get_by_label("Return DSK-01", exact=True).fill("1")
    page.get_by_label("Return reason").fill("Check the left corner for transit damage")
    capture("Record return")
    button(page, "Confirm return").click()
    button(page, "Inspect return").wait_for()
    button(page, "Dashboard").click()
    expect(page.get_by_text("Work queue", exact=True)).to_be_visible()
    capture("Dashboard")
    page.set_viewport_size({"width":390, "height":844})
    capture("Mobile")
    page.set_viewport_size({"width":1440, "height":1040})
    for section, marker in [
        ("Products","Oak writing desk"), ("Sales orders","Inspect return"),
        ("Suppliers","Delivery performance"), ("Purchase orders","PO-1041"),
    ]:
        button(page, section).click()
        page.get_by_text(marker, exact=False).first.wait_for()
        capture(section)


    sequence = ["Dashboard","Mobile","Ask EnterpriseOS","Products","Add product","Upload catalogue","Contacts","Sales orders","New sales order","Partial dispatch","Record return","GST invoices","Create invoice","Profit & loss","Purchase orders","Deliveries","Supplier returns","Suppliers","Inventory","Build planner","Production orders","Finished goods","Invoice review","Purchase journal","Reconciliation","Attendance & pay","Employees","Backups","Workspace","Sign in"]
    for label in sequence:
        if label in images or label in ("Add product", "Sign in"):
            continue
        page.locator("nav").get_by_role("button", name=label, exact=True).click()
        expect(page.locator("h1")).to_have_text(label)
        capture(label)
    button(page, "Products").click()
    button(page, "Add product").click()
    page.locator("dialog").wait_for()
    capture("Add product")
    page.keyboard.press("Escape")
    if page.locator("dialog").is_visible():
        page.reload()
    button(page, "Sign out").click()
    page.locator("input[type=password]").first.wait_for()
    capture("Sign in")
    assert set(sequence) == set(images)
    document = Path("tests/gallery-shell.html").read_text(encoding="utf-8")
    document = document.replace("ALL_SCREENS",json.dumps({k:images[k] for k in sequence}))
    file = OUT / "EnterpriseOS-Preview.html"
    file.write_text(document, encoding="utf-8")
    page.goto(file.resolve().as_uri())
    button(page,"All screens").click()
    for label in sequence:
        page.locator("#features").select_option(label=label)
        page.locator("#screen").evaluate("el=>el.decode()")
        assert page.locator("#screen").get_attribute("alt")==label
    button(page,"Interactive demo").click()
    button(page,"Upload catalogue").click()
    button(page,"Try sample file").click()
    page.get_by_role("checkbox").check()
    button(page,"Import products").click()
    expect(page.locator("#results")).to_contain_text("13 of 13 products")
    page.set_viewport_size({"width":390,"height":844})
    button(page,"All screens").click()
    page.locator("#features").select_option(label="Mobile")
    page.locator("#screen").evaluate("el=>el.decode()")
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    print("Verified", len(sequence), "full-app screens and the interactive sample import")
    # Only static, fictional screenshots are emitted. No keys or live data.
    for i,label in enumerate(sequence):
        encoded=images[label].split(",",1)[1]
        for pos in range(0,len(encoded),12000):
            print("FRAME", i, pos, encoded[pos:pos+12000], flush=True)

def main():
    if not os.environ.get("CI"):
        raise RuntimeError("Run this check in a disposable CI checkout.")
    OUT.mkdir(exist_ok=True)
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
            page = browser.new_page()
            page.set_default_timeout(8000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            render(page, "http://127.0.0.1:" + str(sock.getsockname()[1]), key)
            assert not errors, errors
            browser.close()
        finally:
            server.should_exit = True
            thread.join(5)


if __name__ == "__main__":
    main()
