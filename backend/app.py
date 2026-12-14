import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import service
from .contracts import Document, Invoice, Order, Recipe
from .db import ROOT, engine_for, migrate, transaction
from .demo import seed


def make_app(url=None, demo=False):
    @asynccontextmanager
    async def lifespan(app):
        engine = engine_for(url)
        app.state.db = engine
        try:
            migrate(engine)
            if demo:
                with transaction(engine, write=True) as c:
                    seed(c)
            yield
        finally:
            engine.dispose()

    api = FastAPI(
        title="EnterpriseOS",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs",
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
        return response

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

    @api.get("/api/workspace")
    def workspace():
        with transaction(api.state.db) as c:
            return service.workspace(c)

    @api.get("/api/orders/{oid}")
    def get_order(oid: str):
        with transaction(api.state.db) as c:
            return service.orders(c, oid)[0]

    @api.post("/api/orders", status_code=201)
    def post_order(order: Order):
        with transaction(api.state.db, write=True) as c:
            service.create_order(c, order)
            return service.orders(c, order.id)[0]

    @api.post("/api/orders/{oid}/receipts", status_code=201)
    def receive(oid: str, receipt: Document):
        with transaction(api.state.db, write=True) as c:
            service.add_document(c, oid, receipt)
            return service.orders(c, oid)[0]

    @api.post("/api/orders/{oid}/invoices", status_code=201)
    def invoice(oid: str, bill: Invoice):
        with transaction(api.state.db, write=True) as c:
            service.add_document(c, oid, bill, invoice=True)
            return service.orders(c, oid)[0]

    @api.post("/api/orders/{oid}/review")
    def approve(oid: str):
        with transaction(api.state.db, write=True) as c:
            service.review(c, oid)
            return service.orders(c, oid)[0]

    @api.post("/api/designs", status_code=201)
    def save_design(recipe: Recipe):
        with transaction(api.state.db, write=True) as c:
            service.create_bom(c, recipe)
            return recipe

    @api.get("/api/plan")
    def plan(model: str, revision: str, quantity: int = Query(ge=1, le=1000000)):
        with transaction(api.state.db) as c:
            return service.plan(c, model, revision, quantity)

    public = ROOT / "web" / "out"
    if (public / "index.html").is_file():
        api.mount("/", StaticFiles(directory=public, html=True), name="web")
    return api


url = os.getenv("ENTERPRISEOS_DB")
app = make_app(url, demo=os.getenv("ENTERPRISEOS_DEMO", "0" if url else "1") == "1")
