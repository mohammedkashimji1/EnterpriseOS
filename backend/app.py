import logging
import os
import time
from contextlib import asynccontextmanager
from html import escape
from json import dumps

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import (
    access,
    advisor,
    catalog,
    counts,
    dashboard,
    delivery_history,
    ledger,
    office,
    production,
    recovery,
    reports,
    returns,
    service,
    suppliers,
    valuation,
)
from .contracts import (
    Build,
    Confirm,
    Conversion,
    Credit,
    Invoice,
    Order,
    Receipt,
    Recipe,
    Return,
    Reversal,
    ReverseCredit,
)
from .db import MIGRATIONS, ROOT, engine_for, migrate, transaction
from .demo import seed
from .version import VERSION


def make_app(url=None, demo=False, setup_key=None, *, hosted=None):
    if hosted:
        if demo or url is not None or setup_key is not None:
            raise ValueError("Use only the hosted settings.")
        url, setup_key = hosted.database, hosted.setup

    @asynccontextmanager
    async def lifespan(app):
        engine = engine_for(url, hosted=bool(hosted))
        app.state.db = engine
        try:
            migrate(engine)
            with transaction(engine, write=True) as c:
                recovery.initialize_key(c)
                api.state.local_key = setup_key is None
                api.state.setup = access.initialize(c, setup_key)
                if demo:
                    seed(service.Scope(c, "home"))
            async with recovery.scheduler(app, enabled=setup_key is None):
                yield
        finally:
            engine.dispose()

    api = FastAPI(
        title="EnterpriseOS",
        version=VERSION,
        description="Session cookie required for company records. All monetary values are integer paise. Mutations accept JSON.",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )
    api.state.hosted = bool(hosted)
    api.state.archive = None
    hosts = [hosted.host] if hosted else ["127.0.0.1", "localhost", "testserver"]
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts, www_redirect=False)
    if hosted:
        hosted.install(api)

    @api.exception_handler(SQLAlchemyError)
    async def unavailable(request, exc):
        logging.getLogger("uvicorn.error").error("Database request failed (%s)", type(exc).__name__)
        return JSONResponse({"detail": "Database unavailable. Please retry."}, 503)

    @api.middleware("http")
    async def same_origin(request: Request, call_next):
        started = time.monotonic()
        if hosted:
            if request.headers.get("host") != hosted.host:
                return JSONResponse({"detail": "Invalid host."}, 400)
            if request.url.path in ("/api/docs", "/openapi.json", "/preview.html"):
                return JSONResponse({"detail": "Not found."}, 404)
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("origin")
            expected = f"https://{hosted.host}" if hosted else f"{request.url.scheme}://{request.url.netloc}"
            if (hosted or origin) and origin != expected:
                return JSONResponse({"detail": "Same-origin requests only."}, 403)
            if hosted:
                length = request.headers.get("content-length", "")
                if not length.isdigit() or len(length) > 8 or int(length) > 4_400_000:
                    return JSONResponse({"detail": "Send a JSON body up to 4.4 MB."}, 413)
            if (
                request.headers.get("content-type", "").split(";")[0]
                != "application/json"
            ):
                return JSONResponse({"detail": "Send JSON."}, 415)
        response = await call_next(request)
        if hosted:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
            response.headers["X-Content-Type-Options"] = "nosniff"
            elapsed = round((time.monotonic() - started) * 1000)
            if response.status_code >= 500 or elapsed >= 2000:
                route = getattr(request.scope.get("route"), "path", "unknown")
                logging.getLogger("uvicorn.error").warning(
                    "EnterpriseOS %s %s status=%s ms=%s",
                    request.method, route, response.status_code, elapsed,
                )
        if request.url.path.startswith("/api/") or request.url.path in ("/", "/index.html"):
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
    catalog.install(api)
    counts.install(api)
    office.install(api)
    recovery.install(api)
    advisor.install(api)

    def assigned(order, user):
        if "finance" in access.ACCESS[user["role"]]:
            return order
        for key in (
            "returned_value",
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

    @api.get("/api/company-check", tags=["Workspace"])
    def company_check(request: Request):
        """Owner setup indicators only. No keys, activation codes or employee identifiers."""
        with access.authorized(request, "company") as (s, user):
            now = access.clock()
            team = service.run(
                s,
                """SELECT COUNT(CASE WHEN u.password_hash IS NOT NULL THEN 1 END) AS activated,
                          COUNT(CASE WHEN u.password_hash IS NULL AND u.activation_until>:now
                                     THEN 1 END) AS pending,
                          COUNT(CASE WHEN u.password_hash IS NULL AND COALESCE(u.activation_until,0)<=:now
                                     THEN 1 END) AS expired
                   FROM membership m JOIN users u ON m.login=u.login
                   WHERE m.org=:org AND m.role<>'owner' AND m.active=1""",
                now=now,
            ).mappings().one()
            expires = service.run(
                s, "SELECT expires FROM owner_recovery WHERE login=:login AND expires>:now",
                login=user["login"], now=now,
            ).scalar()
            products = service.run(s, "SELECT COUNT(*) FROM org_catalog WHERE org=:org").scalar_one()
            seller = service.run(
                s, "SELECT 1 FROM org_contacts WHERE org=:org AND kind='Company'"
            ).first()
            folder = api.state.backup_folder
            archive = api.state.archive
            error = api.state.backup_error
            try:
                files = recovery.inventory(api)
                latest = next((f["name"] for f in files if f["name"].endswith(".eos")), None)
                last_backup = latest.split("-")[1] if latest else None
            except OSError:
                error, last_backup = True, None
            return dict(
                products=products, seller=bool(seller), team=dict(team),
                recovery_expires=expires, backup_enabled=bool(folder or archive), hosted=bool(hosted),
                backup_error=error, backup_day=last_backup,
            )

    @api.get("/api/workspace")
    def workspace(request: Request):
        with access.authorized(request) as (s, u):
            data = service.workspace(s)
            rights = access.ACCESS[u["role"]]
            catalog.enrich(s, u, data)
            data["contacts"] = office.contacts(s, u)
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

    @api.post("/api/suppliers/review", tags=["Purchasing"])
    def review_suppliers(doc: delivery_history.CompanyHistory, request: Request):
        """Evaluate the active company's purchases without returning order details."""
        with access.authorized(request, "buy") as (s, user):
            if doc.company != user["org"]:
                raise service.Conflict("The active company changed. Refresh before checking history.")
            return delivery_history.evaluate_company(service.orders(s))

    @api.post("/api/suppliers/evaluate", tags=["Purchasing"])
    def evaluate_deliveries(doc: delivery_history.HistoryFile, request: Request):
        """Compare estimated and promised dates using only the supplied CSV."""
        with access.authorized(request, "buy") as (_, user):
            if doc.company != user["org"]:
                raise service.Conflict("The active company changed. Refresh before checking history.")
            return delivery_history.evaluate_file(doc.content)

    @api.post("/api/orders", status_code=201)
    def post_order(order: Order, request: Request):
        with access.authorized(request, "buy", True) as (s, u):
            service.create_order(s, order)
            access.event(s, u, "Order created", order.id)
            return service.orders(s, order.id)[0]

    @api.post("/api/orders/{oid}/receipts", status_code=201)
    def receive(oid: str, receipt: Receipt, request: Request):
        with access.authorized(request, "receive", True) as (s, u):
            production.lock(s)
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

    @api.get("/api/health", tags=["Service"])
    def health(request: Request) -> reports.Health:
        """Check connectivity and the applied database migration without exposing records."""
        with transaction(request.app.state.db) as conn:
            version = conn.exec_driver_sql(
                "SELECT MAX(version) FROM migrations"
            ).scalar_one()
        if version != len(MIGRATIONS):
            return JSONResponse({"detail": "Database upgrade required."}, 503)
        return reports.Health(status="ok", version=VERSION, schema_version=version)

    @api.get("/preview.html", include_in_schema=False)
    def preview():
        return FileResponse(
            ROOT / "EnterpriseOS-Preview.html",
            media_type="text/html",
            headers={"Cache-Control": "no-store"},
        )

    @api.get("/api/finished-goods", tags=["Production"])
    def finished_goods(request: Request) -> reports.ValuedRegister | reports.Register:
        """Count completed lots. Only finance roles receive costs and lot valuations."""
        with access.authorized(request) as (s, u):
            if not {"stock", "finance"} & access.ACCESS[u["role"]]:
                raise HTTPException(
                    403, "Your role does not include production history."
                )
            return valuation.register(s, "finance" in access.ACCESS[u["role"]])

    @api.post("/api/production/{job}/costs", tags=["Production"], status_code=201)
    def cost_batch(job: str, doc: Conversion, request: Request) -> reports.CostSaved:
        """Save a new revision of total batch labour and overhead. Finance only."""
        with access.authorized(request, "finance", True) as (s, u):
            return valuation.save_costs(s, u, job, doc)

    @api.get("/api/returns", tags=["Supplier returns"])
    def return_register(request: Request) -> reports.ValuedReturns | reports.Returns:
        """List receipt limits and previous returns. Finance roles also see credits."""
        with access.authorized(request, "read") as (s, u):
            return returns.returns(s, "finance" in access.ACCESS[u["role"]])

    @api.post("/api/returns", tags=["Supplier returns"], status_code=201)
    def return_goods(doc: Return, request: Request) -> reports.Saved:
        """Return unreserved material from a specific receipt without changing gross delivery history."""
        with access.authorized(request, "receive", True) as (s, u):
            return returns.record(s, u, doc)

    @api.post("/api/returns/{rid}/void", tags=["Supplier returns"])
    def void_return(rid: str, doc: Reversal, request: Request) -> reports.Saved:
        """Restore the lot after a recording error. Requires administrator access and no active credit."""
        with access.authorized(request, "manage", True) as (s, u):
            return returns.void(s, u, rid, doc)

    @api.post("/api/returns/{rid}/credit", tags=["Supplier returns"], status_code=201)
    def credit_note(rid: str, doc: Credit, request: Request) -> reports.Saved:
        """Post a full supplier credit against a posted purchase. No payment is sent."""
        with access.authorized(request, "finance", True) as (s, u):
            return returns.post_credit(s, u, rid, doc)

    @api.post("/api/returns/{rid}/reverse-credit", tags=["Supplier returns"])
    def reverse_credit(rid: str, doc: ReverseCredit, request: Request) -> reports.Saved:
        """Reverse the named active credit. The physical return stays in effect."""
        with access.authorized(request, "finance", True) as (s, u):
            return returns.reverse_credit(s, u, rid, doc)

    @api.get("/api/reconciliation", tags=["Finance"])
    def reconciliation(request: Request) -> reports.Reconciliation:
        """Compare net receipts and posted purchases by order. Show material and conversion balances separately."""
        with access.authorized(request, "finance") as (s, u):
            return valuation.reconciliation(s)

    @api.get("/api/ready", tags=["Service"])
    def ready(request: Request):
        """Verify the interface and database match the running server."""
        status = health(request)
        if isinstance(status, JSONResponse):
            return status
        if not dashboard.ready():
            return JSONResponse({"detail": "Install the matching dashboard."}, 503)
        return status

    public = dashboard.OUTPUT
    if dashboard.ready():
        api.mount("/", StaticFiles(directory=public, html=True), name="web")
    return api


url = os.getenv("ENTERPRISEOS_DB")
app = make_app(url, demo=os.getenv("ENTERPRISEOS_DEMO", "0") == "1")
