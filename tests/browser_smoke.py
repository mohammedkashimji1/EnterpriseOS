"""CI-only smoke checks against disposable data. No development DB is opened."""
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


def button(page, label):
    return page.get_by_role("button", name=label, exact=True)


def offline(page):
    page.goto(Path("EnterpriseOS-Preview.html").resolve().as_uri())
    button(page,"Production orders").click()
    expect(page.locator(".stats").get_by_text("190",exact=True)).to_be_visible()
    button(page,"Reserve parts").click()
    expect(page.locator(".stats").get_by_text("180",exact=True)).to_be_visible()
    button(page,"Complete").click()
    button(page,"Complete build").click()
    button(page,"Inventory").click()
    wheel=page.get_by_role("row").filter(has_text="WHL-05")
    expect(wheel.get_by_role("cell").nth(2)).to_have_text("900")
    button(page,"Production orders").click()
    button(page,"Reverse").click()
    page.get_by_label("Reason",exact=True).fill("Demo correction")
    button(page,"Reverse completion").click()
    expect(page.locator(".stats").get_by_text("190",exact=True)).to_be_visible()
    button(page,"Suppliers").click()
    expect(page.get_by_text("Supplier performance",exact=True)).to_be_visible()


def signed_in(page, url, setup):
    page.goto(url)
    page.get_by_label("Full name").fill("Demo Owner")
    page.get_by_label("Username").fill("demo.test")
    page.get_by_label("Owner setup code").fill(setup)
    page.get_by_label("Choose a password").fill(secrets.token_urlsafe(20))
    button(page,"Create owner account").click()
    button(page,"Build planner").click()
    page.get_by_label("Production target").fill("10")
    button(page,"Prepare production order").click()
    page.get_by_placeholder("MO-1001").fill("MO-1100")
    button(page,"Reserve parts").click()
    button(page,"Complete").click()
    button(page,"Complete build").click()
    button(page,"Reverse").wait_for()
    button(page,"Inventory").click()
    wheel=page.get_by_role("row").filter(has_text="WHL-05")
    expect(wheel.get_by_role("cell").nth(2)).to_have_text("900")
    button(page,"Production orders").click()
    button(page,"Reverse").click()
    page.get_by_label("Reason",exact=True).fill("Recording error")
    button(page,"Reverse completion").click()
    expect(page.locator(".op-row").get_by_text("Reversed",exact=True)).to_be_visible()
    button(page,"Suppliers").click()
    expect(page.get_by_text("Delivery performance",exact=True)).to_be_visible()
    page.set_viewport_size({"width":390,"height":844})
    expect(page.get_by_text("Delivery history",exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def main():
    if not os.environ.get("CI"):
        raise RuntimeError("Run this check in a disposable CI checkout.")
    with TemporaryDirectory() as directory, socket.socket() as sock, sync_playwright() as p:
        key=secrets.token_urlsafe(24)
        app=make_app("sqlite:///"+(Path(directory)/"test.db").as_posix(),demo=True,setup_key=key)
        sock.bind(("127.0.0.1",0))
        server=uvicorn.Server(uvicorn.Config(app,log_level="warning"))
        thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            deadline=time.monotonic()+12
            while not server.started:
                if time.monotonic()>deadline:
                    raise RuntimeError("Test server did not start")
                time.sleep(.05)
            browser=p.chromium.launch(executable_path=shutil.which("google-chrome"))
            page=browser.new_page()
            page.set_default_timeout(8000)
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            offline(page)
            print("Offline manufacturing workflow passed")
            signed_in(page,"http://127.0.0.1:"+str(sock.getsockname()[1]),key)
            assert not errors, errors
            print("Authenticated production, inventory, reversal and supplier views passed")
            browser.close()
        finally:
            server.should_exit=True
            thread.join(5)


if __name__ == "__main__":
    main()
