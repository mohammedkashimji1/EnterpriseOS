"""Exercise the exact self-contained HTML published as the online demo."""

import json
from pathlib import Path

from playwright.sync_api import expect


def check_demo(browser):
    for width in (1440, 390):
        page = browser.new_page(viewport={"width": width, "height": 930})
        page.set_default_timeout(4500)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        def click(name):
            page.get_by_role("button", name=name, exact=True).click()
        def field(name):
            return page.get_by_label(name, exact=True)
        def shows(text):
            expect(page.locator("body")).to_contain_text(text)
        def layout():
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        def file(name, contents):
            field("Catalogue file").set_input_files({
                "name":name,"mimeType":"application/json" if name.endswith(".json") else "text/csv",
                "buffer":contents.encode("utf8")})
        def accept():
            page.get_by_role("checkbox").check()
            click("Import products")

        page.goto(Path("docs/index.html").resolve().as_uri())
        if errors:
            raise RuntimeError(errors)
        expect(page.get_by_role("heading",name="Dashboard")).to_be_visible()
        layout()
        click("Items at or below minimum 3")
        shows("3 of 11 products")
        click("Upload catalogue")
        for label, product in (("Furniture (10)", "Double-drawer oak desk"),
                               ("LED lighting (10)", "USB reading lamp")):
            click(label)
            shows("10 new products")
            shows("5 components · 5 finished products")
            shows(product)
            layout()
            accept()
            shows("10 products imported into Aero Works.")
            click("Upload catalogue")
        click("Try sample file")
        shows("1 component · 1 finished product")
        accept()
        shows("33 of 33 products")
        page.reload()
        click("Products")
        shows("11 of 11 products")
        click("Upload catalogue")
        click("Try sample file")
        shows("1 component · 1 finished product")
        accept()
        shows("13 of 13 products")
        click("Upload catalogue")
        click("Try sample file")
        shows("Duplicate SKU")
        expect(page.get_by_role("button",name="Import products",exact=True)).to_be_disabled()
        click("Close")
        click("Workspace")
        click("New company")
        field("Company name").fill("Sample workshop")
        click("Create company")
        shows("0 of 0 products")
        click("Add product")
        field("SKU").fill("desk-01")
        field("Product name").fill("Blue desk")
        field("Opening quantity").fill("12")
        field("Selling price (₹)").fill("100.50")
        click("Save product")
        shows("Blue desk")
        shows("₹100.50")
        click("Edit")
        field("Category").fill("Office")
        click("Save changes")
        shows("DESK-01 · Office")
        click("Upload catalogue")
        file("products.json",json.dumps({"products":[
            {"sku":"part-04","name":"Clip","kind":"Component","opening":12,"unit cost":9.5},
            {"sku":"item-09","name":"Stand","kind":"Finished","opening":5,"price":750}]}))
        shows("2 new products")
        accept()
        shows("3 of 3 products")
        layout()
        click("Upload catalogue")
        file("bad.csv","sku,name,kind,price_inr\nP1,First,Finished,900\nP2,Second,Finished,0")
        shows("Product 2")
        expect(page.get_by_role("button",name="Import products",exact=True)).to_be_disabled()
        file("good.csv",'Product code,Product name,Type,Opening stock,Selling price\r\nT-1,"Desk, oak",Finished goods,8,20.45')
        shows("1 new product")
        accept()
        shows("4 of 4 products")
        shows("Desk, oak")
        field("Preview role").select_option(label="Salesperson")
        expect(page.get_by_role("button",name="Add product")).to_have_count(0)
        click("New sales order")
        field("Customer").fill("Demo buyer")
        page.get_by_role("combobox", name="Finished product", exact=True).select_option(value="DESK-01")
        field("Quantity").fill("5")
        shows("Total ₹502.50")
        click("Book order")
        click("Products")
        shows("7 pcs")
        click("Sales orders")
        click("Cancel")
        click("Cancel order")
        click("Products")
        shows("12 pcs")
        field("Preview role").select_option(label="Factory manager")
        click("Workspace")
        click("Aero Works Switch")
        shows("13 of 13 products")
        expect(page.locator("body")).not_to_contain_text("₹")
        click("Production orders")
        click("Reserve parts")
        click("Complete")
        click("Complete build")
        click("Products")
        shows("20 pcs")
        for role in ("Accountant","Product engineer","Warehouse manager","Administrator","Owner"):
            field("Preview role").select_option(label=role)
            layout()
        click("Sales orders")
        click("Dispatch")
        click("Confirm dispatch")
        shows("Dispatched")
        page.reload()
        click("Products")
        shows("11 of 11 products")
        layout()
        assert not errors, errors
        print("Public demo passed at width", width)
        page.close()
