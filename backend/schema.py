"""Migration 2. Keep the original data intact as a read-only upgrade snapshot."""

TABLES = {
    "suppliers": "name TEXT NOT NULL, PRIMARY KEY(org,name)",
    "products": "sku TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY(org,sku)",
    "orders": """id TEXT NOT NULL, supplier TEXT NOT NULL,due DATE NOT NULL,created_at TEXT NOT NULL,
        PRIMARY KEY(org,id), FOREIGN KEY(org,supplier) REFERENCES org_suppliers(org,name)""",
    "order_lines": """order_id TEXT NOT NULL,sku TEXT NOT NULL,
        units INTEGER NOT NULL CHECK(units>0),price BIGINT NOT NULL CHECK(price>0),
        PRIMARY KEY(org,order_id,sku), FOREIGN KEY(org,order_id) REFERENCES org_orders(org,id),
        FOREIGN KEY(org,sku) REFERENCES org_products(org,sku)""",
    "receipts": """id TEXT NOT NULL,order_id TEXT NOT NULL,created_at TEXT NOT NULL,
        PRIMARY KEY(org,id),UNIQUE(org,id,order_id),
        FOREIGN KEY(org,order_id) REFERENCES org_orders(org,id)""",
    "receipt_lines": """receipt_id TEXT NOT NULL,order_id TEXT NOT NULL,sku TEXT NOT NULL,
        units INTEGER NOT NULL CHECK(units>0),PRIMARY KEY(org,receipt_id,sku),
        FOREIGN KEY(org,receipt_id,order_id) REFERENCES org_receipts(org,id,order_id),
        FOREIGN KEY(org,order_id,sku) REFERENCES org_order_lines(org,order_id,sku)""",
    "invoices": """id TEXT NOT NULL,order_id TEXT NOT NULL,created_at TEXT NOT NULL,
        PRIMARY KEY(org,id),UNIQUE(org,order_id),UNIQUE(org,id,order_id),
        FOREIGN KEY(org,order_id) REFERENCES org_orders(org,id)""",
    "invoice_lines": """invoice_id TEXT NOT NULL,order_id TEXT NOT NULL,sku TEXT NOT NULL,
        units INTEGER NOT NULL CHECK(units>0),price BIGINT NOT NULL CHECK(price>0),
        PRIMARY KEY(org,invoice_id,sku),
        FOREIGN KEY(org,invoice_id,order_id) REFERENCES org_invoices(org,id,order_id),
        FOREIGN KEY(org,order_id,sku) REFERENCES org_order_lines(org,order_id,sku)""",
    "reviews": """invoice_id TEXT NOT NULL, created_at TEXT NOT NULL,
        amount BIGINT NOT NULL CHECK(amount>0),PRIMARY KEY(org,invoice_id),
        FOREIGN KEY(org,invoice_id) REFERENCES org_invoices(org,id)""",
    "bom": """model TEXT NOT NULL, revision TEXT NOT NULL, sku TEXT NOT NULL,
        units INTEGER NOT NULL CHECK(units>0),PRIMARY KEY(org,model,revision,sku),
        FOREIGN KEY(org,sku) REFERENCES org_products(org,sku)""",
}

ACCESS = [
    "CREATE TABLE companies (id TEXT PRIMARY KEY, name TEXT NOT NULL)",
    "INSERT INTO companies VALUES ('home', 'Aero Works')",
    """CREATE TABLE users (login TEXT PRIMARY KEY, name TEXT NOT NULL, password_hash TEXT,
        activation_hash TEXT UNIQUE, activation_until BIGINT)""",
    """CREATE TABLE membership (org TEXT REFERENCES companies(id), login TEXT REFERENCES users(login),
        role TEXT NOT NULL CHECK(role IN ('owner','admin','accountant','warehouse','engineer')),
        active INTEGER NOT NULL CHECK(active IN (0,1)), PRIMARY KEY(org,login))""",
    """CREATE TABLE sessions (token_hash TEXT PRIMARY KEY, login TEXT NOT NULL, org TEXT NOT NULL,
        expires BIGINT NOT NULL, FOREIGN KEY(org,login) REFERENCES membership(org,login))""",
    "CREATE INDEX session_owner ON sessions(org,login)",
    """CREATE TABLE events (id TEXT PRIMARY KEY,org TEXT NOT NULL,login TEXT NOT NULL,
        action TEXT NOT NULL, subject TEXT NOT NULL,stamp TEXT NOT NULL,
        FOREIGN KEY(org,login) REFERENCES membership(org,login))""",
    "CREATE INDEX recent_events ON events(org,stamp)",
]
for name, definition in TABLES.items():
    ACCESS.extend(
        [
            f"CREATE TABLE org_{name} (org TEXT NOT NULL REFERENCES companies(id), {definition})",
            f"INSERT INTO org_{name} SELECT 'home', old.* FROM {name} old",
        ]
    )

ACCESS.extend(
    [
        "CREATE INDEX scoped_receipts ON org_receipt_lines(org,order_id,sku)",
        """CREATE TABLE journals (org TEXT NOT NULL,invoice TEXT NOT NULL,
       kind TEXT NOT NULL CHECK(kind IN ('post','reverse')), login TEXT NOT NULL,
       stamp TEXT NOT NULL, note TEXT NOT NULL, amount BIGINT NOT NULL CHECK(amount>0),
       PRIMARY KEY(org,invoice,kind),FOREIGN KEY(org,invoice) REFERENCES org_reviews(org,invoice_id),
       FOREIGN KEY(org,login) REFERENCES membership(org,login))""",
    ]
)

# Migration 3: receipt dates, frozen production requirements and lot usage.
PRODUCTION = [
    "ALTER TABLE org_receipts ADD COLUMN delivered_on DATE",
    """CREATE TABLE org_builds(
        org TEXT NOT NULL REFERENCES companies(id), id TEXT NOT NULL,
        model TEXT NOT NULL, revision TEXT NOT NULL, quantity INTEGER NOT NULL CHECK(quantity>0),
        state TEXT NOT NULL CHECK(state IN ('Reserved','Completed','Cancelled','Reversed')),
        creator TEXT NOT NULL, created_at TEXT NOT NULL, updated_by TEXT NOT NULL,
        updated_at TEXT NOT NULL, reason TEXT NOT NULL,
        PRIMARY KEY(org,id), FOREIGN KEY(org,creator) REFERENCES membership(org,login),
        FOREIGN KEY(org,updated_by) REFERENCES membership(org,login))""",
    """CREATE TABLE org_requirements(
        org TEXT NOT NULL, job TEXT NOT NULL, sku TEXT NOT NULL, units BIGINT NOT NULL CHECK(units>0),
        PRIMARY KEY(org,job,sku), FOREIGN KEY(org,job) REFERENCES org_builds(org,id),
        FOREIGN KEY(org,sku) REFERENCES org_products(org,sku))""",
    """CREATE TABLE org_issues(
        org TEXT NOT NULL, job TEXT NOT NULL, sku TEXT NOT NULL, receipt_id TEXT NOT NULL,
        units BIGINT NOT NULL CHECK(units>0), PRIMARY KEY(org,job,sku,receipt_id),
        FOREIGN KEY(org,job,sku) REFERENCES org_requirements(org,job,sku),
        FOREIGN KEY(org,receipt_id,sku) REFERENCES org_receipt_lines(org,receipt_id,sku))""",
    "CREATE INDEX issue_lot ON org_issues(org,receipt_id,sku)",
]
