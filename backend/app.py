import os
from contextlib import asynccontextmanager
from html import escape
from json import dumps

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import access, ledger, production, service, suppliers
from .contracts import Build, Confirm, Invoice, Order, Receipt, Recipe, Reversal
from .db import ROOT, engine_for, migrate, transaction
from .demo import seed


def make_app(url=None, demo=False, setup_key=None):
    @asynccontextmanager
    async def lifespan(app):
        engine = engine_for(url)
        app.state.db = engine
        try:
            migrate(engine)
            with transaction(engine, write=True) as c:
                api.state.local_key = setup_key is None
                api.state.setup = access.initialize(c, setup_key)
                if demo:
                    seed(service.Scope(c, "home"))
            yield
        finally:
            engine.dispose()

    api = FastAPI(
        title="EnterpriseOS",
        version="0.3.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )
    api.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )

    @api.middleware("http")
    async def same_origin(request: Request, call_next):
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("origin")
            if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
                return JSONResponse({"detail": "Local requests only."}, 403)
            if (
                request.headers.get("content-type", "").split(";")[0]
                != "application/json"
            ):
                return JSONResponse({"detail": "Send JSON."}, 415)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; connect-src 'self'; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
            "frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'"
        )
        return response

    @api.get("/api/docs", response_class=HTMLResponse, include_in_schema=False)
    def docs():
        # Do not load third-party scripts in the workspace's authenticated origin.
        schema = api.openapi()

        def section(label, value):
            return (
                f"<details><summary>{escape(label)}</summary>"
                f"<pre>{escape(dumps(value, indent=2))}</pre></details>"
            )

        routes = "".join(
            section(f"{method.upper()}  {path}", operation)
            for path, methods in schema["paths"].items()
            for method, operation in methods.items()
        )
        models = "".join(
            section(name, model)
            for name, model in schema["components"]["schemas"].items()
        )
        return (
            '<!doctype html><meta charset="utf-8"><meta name="viewport" '
            'content="width=device-width,initial-scale=1"><title>EnterpriseOS API</title>'
            "<style>body{max-width:860px;margin:3rem auto;padding:0 1rem;"
            "font:16px system-ui;color:#233444}a{color:#385a7e}"
            "details{padding:1rem 0;border-bottom:1px solid #e5eaf0}"
            "summary{cursor:pointer;font:14px monospace}pre{overflow:auto;"
            "padding:1rem;background:#f7f9fb}</style>"
            '<a href="/">EnterpriseOS</a> / <a href="/openapi.json">OpenAPI JSON</a>'
            f"<h1>API reference</h1><p>Local workspace · v{api.version}</p>"
            f"<h2>Endpoints</h2>{routes}<h2>Data models</h2>{models}"
        )

    @api.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        # Invalid payloads can contain credentials. Never reflect the rejected values.
        return JSONResponse(
            {
                "detail": [
                    {"msg": ".".join(map(str, e["loc"][1:])) + " · " + e["msg"]}
                    for e in exc.errors()
                ]
            },
            422,
        )

    @api.exception_handler(service.Conflict)
    @api.exception_handler(service.Missing)
    @api.exception_handler(IntegrityError)
    async def rejected(request, exc):
        detail = (
            "This document ID is already used or references an invalid record."
            if isinstance(exc, IntegrityError)
            else str(exc)
        )
        return JSONResponse(
            {"detail": detail}, 404 if isinstance(exc, service.Missing) else 409
        )

    access.install(api)

    def assigned(order, user):
        if "finance" in access.ACCESS[user["role"]]:
            return order
        for key in (
            "ordered_value",
            "received_value",
            "billed_value",
            "variance",
            "invoice",
            "invoice_at",
            "reviewed_at",
        ):
            order.pop(key, None)
        order["issues"] = []
        order["status"] = (
            "Received"
            if all(l["received"] == l["units"] for l in order["lines"])
            else "Open"
        )
        for line in order["lines"]:
            for key in ("price", "bill_price", "billed"):
                line.pop(key, None)
        return order

    def strip_cost(items):
        for part in items:
            part.pop("value", None)
            part.pop("price", None)

    @api.get("/api/workspace")
    def workspace(request: Request):
        with access.authorized(request) as (s, u):
            data = service.workspace(s)
            rights = access.ACCESS[u["role"]]
            data["jobs"] = production.jobs(s) if "stock" in rights else []
            data["suppliers"] = (
                suppliers.report(data["orders"]) if "read" in rights else None
            )
            data["today"] = service.business_day()
            data["user"] = access.session_info(s.conn, u)
            data["orders"] = (
                [assigned(o, u) for o in data["orders"]] if "read" in rights else []
            )
            if "finance" not in rights:
                strip_cost(data["stock"])
            if "stock" not in rights:
                data["stock"] = []
            if "design" not in rights:
                data["designs"] = []
            return data

    @api.get("/api/orders/{oid}")
    def get_order(oid: str, request: Request):
        with access.authorized(request, "read") as (s, u):
            return assigned(service.orders(s, oid)[0], u)

    @api.post("/api/orders", status_code=201)
    def post_order(order: Order, request: Request):
        with access.authorized(request, "buy", True) as (s, u):
            service.create_order(s, order)
            access.event(s, u, "Order created", order.id)
            return service.orders(s, order.id)[0]

    @api.post("/api/orders/{oid}/receipts", status_code=201)
    def receive(oid: str, receipt: Receipt, request: Request):
        with access.authorized(request, "receive", True) as (s, u):
            service.add_document(s, oid, receipt)
            access.event(s, u, "Delivery received", oid + " / " + receipt.id)
            return assigned(service.orders(s, oid)[0], u)

    @api.post("/api/orders/{oid}/invoices", status_code=201)
    def invoice(oid: str, bill: Invoice, request: Request):
        with access.authorized(request, "finance", True) as (s, u):
            service.add_document(s, oid, bill, invoice=True)
            access.event(s, u, "Invoice recorded", oid + " / " + bill.id)
            return service.orders(s, oid)[0]

    @api.post("/api/orders/{oid}/review")
    def approve(oid: str, request: Request):
        with access.authorized(request, "finance", True) as (s, u):
            service.review(s, oid)
            access.event(s, u, "Invoice approved", oid)
            return service.orders(s, oid)[0]

    @api.post("/api/designs", status_code=201)
    def save_design(recipe: Recipe, request: Request):
        with access.authorized(request, "design", True) as (s, u):
            service.create_bom(s, recipe)
            access.event(
                s, u, "Design revision created", recipe.model + " / " + recipe.id
            )
            return recipe

    @api.get("/api/plan")
    def plan(
        request: Request,
        model: str,
        revision: str,
        quantity: int = Query(ge=1, le=1000000),
    ):
        with access.authorized(request, "design") as (s, u):
            result = service.plan(s, model, revision, quantity)
            if "finance" not in access.ACCESS[u["role"]]:
                strip_cost(result["parts"])
            return result

    @api.post("/api/production", status_code=201)
    def reserve(doc: Build, request: Request):
        with access.authorized(request, "design", True) as (s, u):
            return production.reserve(s, u, doc)

    @api.post("/api/production/{job}/complete")
    def complete(job: str, doc: Confirm, request: Request):
        with access.authorized(request, "receive", True) as (s, u):
            return production.transition(s, u, job, "Completed")

    @api.post("/api/production/{job}/cancel")
    def cancel(job: str, doc: Reversal, request: Request):
        with access.authorized(request, "design", True) as (s, u):
            return production.transition(s, u, job, "Cancelled", doc.reason)

    @api.post("/api/production/{job}/reverse")
    def reverse_job(job: str, doc: Reversal, request: Request):
        with access.authorized(request, "manage", True) as (s, u):
            return production.transition(s, u, job, "Reversed", doc.reason)

    @api.get("/api/ledger")
    def entries(request: Request):
        with access.authorized(request, "finance") as (s, u):
            return ledger.ledger(s)

    @api.post("/api/orders/{oid}/post", status_code=201)
    def post(oid: str, request: Request):
        with access.authorized(request, "finance", True) as (s, u):
            return ledger.change(s, u, oid)

    @api.post("/api/orders/{oid}/reverse", status_code=201)
    def reverse(oid: str, doc: Reversal, request: Request):
        with access.authorized(request, "finance", True) as (s, u):
            return ledger.change(s, u, oid, True, doc.reason)

    public = ROOT / "web" / "out"
    if (public / "index.html").is_file():
        api.mount("/", StaticFiles(directory=public, html=True), name="web")
    return api


url = os.getenv("ENTERPRISEOS_DB")
app = make_app(url, demo=os.getenv("ENTERPRISEOS_DEMO", "0" if url else "1") == "1")
