"""Versioned schema for SQLite and PostgreSQL."""

from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event, text

from .schema import (
    ACCESS,
    DAMAGE,
    DELIVERIES,
    CATALOG,
    COUNTS,
    FINANCE,
    FULFILMENT,
    OFFICE,
    POSTGRES_ROLES,
    PRODUCTION,
    PROTECTION,
    SQLITE_ROLES,
    VALUATION,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "enterpriseos.db"

# Migrations are append-only. Statements use common PostgreSQL and SQLite types.
MIGRATIONS = [
    [
        """CREATE TABLE suppliers (
            name VARCHAR(80) PRIMARY KEY)""",
        """CREATE TABLE products (
            sku VARCHAR(32) PRIMARY KEY, name VARCHAR(80) NOT NULL)""",
        """CREATE TABLE orders (
            id VARCHAR(32) PRIMARY KEY,
            supplier VARCHAR(80) NOT NULL REFERENCES suppliers(name),
            due DATE NOT NULL, created_at VARCHAR(40) NOT NULL)""",
        """CREATE TABLE order_lines (
            order_id VARCHAR(32) REFERENCES orders(id), sku VARCHAR(32) REFERENCES products(sku),
            units INTEGER NOT NULL CHECK(units > 0), price BIGINT NOT NULL CHECK(price > 0),
            PRIMARY KEY (order_id, sku))""",
        """CREATE TABLE receipts (
            id VARCHAR(32) PRIMARY KEY, order_id VARCHAR(32) NOT NULL REFERENCES orders(id),
            created_at VARCHAR(40) NOT NULL, UNIQUE(id, order_id))""",
        """CREATE TABLE receipt_lines (
            receipt_id VARCHAR(32), order_id VARCHAR(32) NOT NULL, sku VARCHAR(32),
            units INTEGER NOT NULL CHECK(units > 0), PRIMARY KEY (receipt_id,sku),
            FOREIGN KEY(receipt_id,order_id) REFERENCES receipts(id,order_id),
            FOREIGN KEY(order_id,sku) REFERENCES order_lines(order_id,sku))""",
        """CREATE TABLE invoices (
            id VARCHAR(32) PRIMARY KEY, order_id VARCHAR(32) UNIQUE NOT NULL REFERENCES orders(id),
            created_at VARCHAR(40) NOT NULL, UNIQUE(id, order_id))""",
        """CREATE TABLE invoice_lines (
            invoice_id VARCHAR(32), order_id VARCHAR(32) NOT NULL, sku VARCHAR(32),
            units INTEGER NOT NULL CHECK(units > 0), price BIGINT NOT NULL CHECK(price > 0),
            PRIMARY KEY(invoice_id,sku),
            FOREIGN KEY(invoice_id,order_id) REFERENCES invoices(id,order_id),
            FOREIGN KEY(order_id,sku) REFERENCES order_lines(order_id,sku))""",
        """CREATE TABLE reviews (
            invoice_id VARCHAR(32) PRIMARY KEY REFERENCES invoices(id),
            created_at VARCHAR(40) NOT NULL, amount BIGINT NOT NULL CHECK(amount > 0))""",
        """CREATE TABLE bom (
            model VARCHAR(80), revision VARCHAR(32), sku VARCHAR(32) REFERENCES products(sku),
            units INTEGER NOT NULL CHECK(units > 0), PRIMARY KEY(model,revision,sku))""",
        "CREATE INDEX receipt_lookup ON receipt_lines(order_id, sku)",
    ],
    ACCESS,
    PRODUCTION,
    VALUATION,
    CATALOG,
    OFFICE,
    PROTECTION,
    COUNTS,
    FINANCE,
    FULFILMENT,
    DELIVERIES,
    DAMAGE,
    ["""CREATE TABLE auth_windows (
        bucket VARCHAR(64) PRIMARY KEY, expires BIGINT NOT NULL, attempts INTEGER NOT NULL
    )"""],
]


def engine_for(url=None, *, hosted=False):
    if url is None:
        DEFAULT_DB.parent.mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{DEFAULT_DB.as_posix()}"
    options = {}
    if hosted and getattr(url, "drivername", "").startswith("postgresql"):
        # Small per-instance pools and no named prepared statements on pooled Neon.
        options = dict(pool_size=3, max_overflow=2, pool_timeout=8,
                       connect_args={"prepare_threshold": None}, hide_parameters=True)
    engine = create_engine(url, pool_pre_ping=True, **options)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def setup(conn, _):
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=10000")

    return engine


@contextmanager
def transaction(engine, write=False):
    with engine.begin() as conn:
        if engine.dialect.name == "sqlite":
            conn.exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")
        elif not write:
            conn.exec_driver_sql(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
            )
        yield conn


@contextmanager
def migration_connection(engine):
    if engine.dialect.name != "sqlite":
        with transaction(engine, write=True) as conn:
            yield conn
        return
    # SQLite requires rebuilding membership to extend its CHECK constraint.
    with engine.connect() as conn:
        try:
            conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            yield conn
            if conn.exec_driver_sql("PRAGMA foreign_key_check").first():
                raise RuntimeError("Migration failed the foreign key check.")
            conn.commit()
        finally:
            conn.rollback()
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")


def migrate(engine):
    with migration_connection(engine) as conn:
        apply_migrations(conn)


def apply_migrations(conn):
    """Caller owns the transaction, including imports into a new database."""
    if conn.dialect.name == "postgresql":
        conn.exec_driver_sql("SELECT pg_advisory_xact_lock(7152026)")
    conn.execute(
        text("CREATE TABLE IF NOT EXISTS migrations (version INTEGER PRIMARY KEY)")
    )
    version = conn.execute(
        text("SELECT COALESCE(MAX(version),0) FROM migrations")
    ).scalar_one()
    if version > len(MIGRATIONS):
        raise RuntimeError("Database is newer than this app.")
    for number, statements in enumerate(MIGRATIONS[version:], version + 1):
        if number == 5:
            roles = (
                SQLITE_ROLES if conn.dialect.name == "sqlite" else POSTGRES_ROLES
            )
            for statement in roles:
                conn.execute(text(statement))
        for statement in statements:
            conn.execute(text(statement))
        conn.execute(text("INSERT INTO migrations VALUES (:n)"), {"n": number})
