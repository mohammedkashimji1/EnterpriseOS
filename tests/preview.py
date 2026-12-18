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
        assert page.locator("input[type=password], .protection").count() == 0
        pic = page.screenshot(type="jpeg", quality=90, animations="disabled", full_page=True)
        (OUT / (label + ".jpg")).write_bytes(pic)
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
    button(page, "Confirm dispatch").click()
    expect(order.locator(".tag")).to_have_text("Partial")
    button(page, "GST invoices").click()
    button(page, "New invoice").click()
    page.locator("dialog select[name=dispatch]").select_option("DSP-205")
    page.get_by_label("HSN code").fill("9403")
    page.get_by_label("GST rate (%)").fill("18")
    page.get_by_label("Verified unit cost").fill("8400")
    button(page, "Record invoice").click()
    expect(page.get_by_role("row").filter(has_text="DSP-205")).to_contain_text("Unpaid")
    capture("GST invoices")
    button(page, "Sales orders").click()
    order.get_by_role("button", name="Record return").click()
    page.locator("dialog select[name=condition]").select_option("hold")
    page.get_by_label("Return reference").fill("RET-101")
    page.get_by_label("Return DSK-01", exact=True).fill("1")
    page.get_by_label("Return reason").fill("Check the left corner for transit damage")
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

    document = """<!doctype html><html lang="en"><meta charset="utf-8"><title>EnterpriseOS · Preview</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<style>
*{box-sizing:border-box} body{font:15px system-ui;color:#192b40;background:#eef1f5;margin:0}
header{padding:16px 3vw;background:white;border-bottom:1px solid #d6e0e9}
nav{display:flex;gap:6px;overflow:auto;padding:13px 0 2px}
small{margin-left:12px;color:#607186}button{white-space:nowrap;padding:9px 14px;border:1px solid #dae1e8;background:white;border-radius:8px;color:#354e69;cursor:pointer}
button[aria-pressed=true]{color:white;background:#304f73}
img{display:block;margin:16px auto;max-width:96vw;border-radius:8px;box-shadow:0 3px 16px #182b4410}img.zoom{max-width:none}
</style><header><strong>EnterpriseOS · v0.9</strong><small>Sample screens · Select a view, then click the image to zoom</small><nav></nav></header><img alt="Dashboard">
<script>const images=IMAGES;const view=document.querySelector('img');const nav=document.querySelector('nav');
function select(name){view.src=images[name];view.alt=name;view.className='';for(const b of nav.children)b.setAttribute('aria-pressed',String(b.textContent===name))}
for(const label of ['Dashboard','Products','Upload catalogue','New sales order','Sales orders','GST invoices','Purchase orders','Finished goods','Suppliers','Mobile']){
const b=document.createElement('button');b.textContent=label;b.onclick=()=>select(label);nav.append(b)}
view.onclick=()=>view.classList.toggle('zoom');select('Dashboard')</script></html>"""
    file = OUT / "EnterpriseOS-Tour.html"
    file.write_text(document.replace("IMAGES",json.dumps(images)), encoding="utf-8")
    page.goto(file.resolve().as_uri())
    for label in images:
        button(page, label).click()
        page.locator("img").evaluate("el=>el.decode()")
        assert page.locator("img").get_attribute("alt")==label
    print("Verified ten preview panels from the sample database")
    # Only the fictional gallery can be rendered here. No session or application state is exported.
    for label in ("Dashboard","Products","Upload catalogue","Mobile"):
        print("Sample screen " + label)
        button(page, label).click()
        frame = page.locator("img")
        frame.evaluate("el=>el.decode()")
        encoded = base64.b64encode(frame.screenshot(type="jpeg",quality=75)).decode("ascii")
        for pos in range(0, len(encoded), 12000):
            print("JPEG", label, pos, encoded[pos:pos+12000])
        print("End sample screen")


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
