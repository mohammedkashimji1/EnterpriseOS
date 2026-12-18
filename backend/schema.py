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

# Migration 4. Historic issues already identify the exact lots of each batch.
VALUATION = [
    """CREATE TABLE org_costs (
        org TEXT NOT NULL, job TEXT NOT NULL, version INTEGER NOT NULL CHECK(version>0),
        labour BIGINT NOT NULL CHECK(labour>=0), overhead BIGINT NOT NULL CHECK(overhead>=0),
        note TEXT NOT NULL, stamp TEXT NOT NULL, login TEXT NOT NULL,
        PRIMARY KEY(org,job,version), FOREIGN KEY(org,job) REFERENCES org_builds(org,id),
        FOREIGN KEY(org,login) REFERENCES membership(org,login))""",
    """CREATE TABLE org_returns (
        org TEXT NOT NULL, id TEXT NOT NULL, receipt_id TEXT NOT NULL, sku TEXT NOT NULL,
        units INTEGER NOT NULL CHECK(units>0), reason TEXT NOT NULL,
        login TEXT NOT NULL, stamp TEXT NOT NULL,
        voided_by TEXT, voided_at TEXT, void_reason TEXT,
        PRIMARY KEY(org,id),
        FOREIGN KEY(org,receipt_id,sku) REFERENCES org_receipt_lines(org,receipt_id,sku),
        FOREIGN KEY(org,login) REFERENCES membership(org,login),
        FOREIGN KEY(org,voided_by) REFERENCES membership(org,login))""",
    "CREATE INDEX return_lot ON org_returns(org,receipt_id,sku)",
    """CREATE TABLE org_credits (
        org TEXT NOT NULL, id TEXT NOT NULL, return_id TEXT NOT NULL,
        invoice TEXT NOT NULL, amount BIGINT NOT NULL CHECK(amount>0),
        login TEXT NOT NULL, stamp TEXT NOT NULL,
        reversed_by TEXT, reversed_at TEXT, reason TEXT,
        PRIMARY KEY(org,id),
        FOREIGN KEY(org,return_id) REFERENCES org_returns(org,id),
        FOREIGN KEY(org,invoice) REFERENCES org_reviews(org,invoice_id),
        FOREIGN KEY(org,login) REFERENCES membership(org,login),
        FOREIGN KEY(org,reversed_by) REFERENCES membership(org,login))""",
    """CREATE UNIQUE INDEX one_active_credit ON org_credits(org,return_id)
       WHERE reversed_at IS NULL""",
    """CREATE VIEW lot_balances AS
        SELECT l.org,l.receipt_id,l.order_id,l.sku,l.units,p.price,
          l.units-COALESCE((
            SELECT SUM(i.units) FROM org_issues i JOIN org_builds b
              ON b.org=i.org AND b.id=i.job
            WHERE i.org=l.org AND i.receipt_id=l.receipt_id AND i.sku=l.sku
              AND b.state='Completed'),0)-COALESCE((
            SELECT SUM(t.units) FROM org_returns t WHERE t.org=l.org
              AND t.receipt_id=l.receipt_id AND t.sku=l.sku AND t.voided_at IS NULL
          ),0) AS remaining
        FROM org_receipt_lines l JOIN org_order_lines p
          ON p.org=l.org AND p.order_id=l.order_id AND p.sku=l.sku""",
]

# Migration 5. Extend memberships without replacing accounts or session data.
ROLES = "('owner','admin','accountant','warehouse','engineer','sales','factory')"
SQLITE_ROLES = [
    f"""CREATE TABLE membership_v5 (org TEXT REFERENCES companies(id),login TEXT REFERENCES users(login),
        role TEXT NOT NULL CHECK(role IN {ROLES}),active INTEGER NOT NULL CHECK(active IN (0,1)),
        PRIMARY KEY(org,login))""",
    "INSERT INTO membership_v5 SELECT org,login,role,active FROM membership",
    "DROP TABLE membership",
    "ALTER TABLE membership_v5 RENAME TO membership",
]
POSTGRES_ROLES = [
    "ALTER TABLE membership DROP CONSTRAINT membership_role_check",
    f"ALTER TABLE membership ADD CONSTRAINT membership_role_check CHECK(role IN {ROLES})",
]
CATALOG = [
    """CREATE TABLE org_catalog(
        org TEXT NOT NULL REFERENCES companies(id), sku TEXT NOT NULL, name TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('Component','Finished')),
        category TEXT NOT NULL DEFAULT '', unit TEXT NOT NULL DEFAULT 'pcs',
        description TEXT NOT NULL DEFAULT '', price BIGINT NOT NULL DEFAULT 0 CHECK(price>=0),
        minimum INTEGER NOT NULL DEFAULT 0 CHECK(minimum>=0),
        opening INTEGER NOT NULL DEFAULT 0 CHECK(opening>=0),
        opening_cost BIGINT NOT NULL DEFAULT 0 CHECK(opening_cost>=0),
        version INTEGER NOT NULL DEFAULT 1 CHECK(version>0),
        PRIMARY KEY(org,sku))""",
    "CREATE UNIQUE INDEX model_sku ON org_catalog(org,name) WHERE kind='Finished'",
    "INSERT INTO org_catalog(org,sku,name,kind) SELECT org,sku,name,'Component' FROM org_products",
    """CREATE TABLE org_opening_issues(
        org TEXT NOT NULL, job TEXT NOT NULL, sku TEXT NOT NULL, units BIGINT NOT NULL CHECK(units>0),
        PRIMARY KEY(org,job,sku), FOREIGN KEY(org,job,sku) REFERENCES org_requirements(org,job,sku),
        FOREIGN KEY(org,sku) REFERENCES org_catalog(org,sku))""",
    """CREATE VIEW opening_lots AS
        SELECT c.org,c.sku,c.opening,c.opening_cost AS price,
          c.opening-COALESCE((SELECT SUM(i.units) FROM org_opening_issues i
             JOIN org_builds b ON b.org=i.org AND b.id=i.job
             WHERE i.org=c.org AND i.sku=c.sku AND b.state='Completed'),0) AS remaining
        FROM org_catalog c WHERE c.kind='Component' AND c.opening>0""",
    """CREATE TABLE org_sales(
        org TEXT NOT NULL, id TEXT NOT NULL, customer TEXT NOT NULL, sku TEXT NOT NULL,
        units INTEGER NOT NULL CHECK(units>0), price BIGINT NOT NULL CHECK(price>0),
        state TEXT NOT NULL CHECK(state IN ('Booked','Dispatched','Cancelled')),
        creator TEXT NOT NULL, created_at TEXT NOT NULL, updated_by TEXT NOT NULL,
        updated_at TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
        PRIMARY KEY(org,id), FOREIGN KEY(org,sku) REFERENCES org_catalog(org,sku),
        FOREIGN KEY(org,creator) REFERENCES membership(org,login),
        FOREIGN KEY(org,updated_by) REFERENCES membership(org,login))""",
    "CREATE INDEX sales_by_product ON org_sales(org,sku,state)",
]

# Migration 6. Keep invoice identity and money independent of mutable contact fields.
OFFICE = [
    """CREATE TABLE org_contacts(
        org TEXT NOT NULL REFERENCES companies(id), kind TEXT NOT NULL CHECK(kind IN ('Customer','Supplier','Company')),
        name TEXT NOT NULL, phone TEXT NOT NULL, email TEXT NOT NULL, address TEXT NOT NULL,
        gstin TEXT NOT NULL, region TEXT NOT NULL, version INTEGER NOT NULL CHECK(version>0),
        PRIMARY KEY(org,kind,name))""",
    """CREATE TABLE org_bills(
        org TEXT NOT NULL, id TEXT NOT NULL, sale TEXT NOT NULL, dated TEXT NOT NULL,
        details TEXT NOT NULL, revenue BIGINT NOT NULL CHECK(revenue>0), cost BIGINT NOT NULL CHECK(cost>=0),
        cgst BIGINT NOT NULL, local_tax BIGINT NOT NULL, igst BIGINT NOT NULL, total BIGINT NOT NULL CHECK(total>0),
        creator TEXT NOT NULL, PRIMARY KEY(org,id), UNIQUE(org,sale),
        FOREIGN KEY(org,sale) REFERENCES org_sales(org,id),
        FOREIGN KEY(org,creator) REFERENCES membership(org,login))""",
    """CREATE TABLE org_payments(
        org TEXT NOT NULL, id TEXT NOT NULL, bill TEXT NOT NULL, amount BIGINT NOT NULL CHECK(amount>0),
        method TEXT NOT NULL, dated TEXT NOT NULL, creator TEXT NOT NULL,
        PRIMARY KEY(org,id), FOREIGN KEY(org,bill) REFERENCES org_bills(org,id),
        FOREIGN KEY(org,creator) REFERENCES membership(org,login))""",
    """CREATE TABLE org_attendance(
        org TEXT NOT NULL, employee TEXT NOT NULL, dated TEXT NOT NULL, state TEXT NOT NULL,
        creator TEXT NOT NULL, PRIMARY KEY(org,employee,dated),
        FOREIGN KEY(org,employee) REFERENCES membership(org,login),
        FOREIGN KEY(org,creator) REFERENCES membership(org,login))""",
    """CREATE TABLE org_payroll(
        org TEXT NOT NULL, employee TEXT NOT NULL, period TEXT NOT NULL, through_day TEXT NOT NULL,
        daily BIGINT NOT NULL, half_days INTEGER NOT NULL, bonus BIGINT NOT NULL, deductions BIGINT NOT NULL,
        gross BIGINT NOT NULL, net BIGINT NOT NULL, in_cost INTEGER NOT NULL,
        creator TEXT NOT NULL, paid TEXT, PRIMARY KEY(org,employee,period),
        FOREIGN KEY(org,employee) REFERENCES membership(org,login),
        FOREIGN KEY(org,creator) REFERENCES membership(org,login))""",
    """CREATE TABLE org_expenses(
        org TEXT NOT NULL, id TEXT NOT NULL, dated TEXT NOT NULL, category TEXT NOT NULL,
        note TEXT NOT NULL, amount BIGINT NOT NULL CHECK(amount>0), creator TEXT NOT NULL,
        PRIMARY KEY(org,id), FOREIGN KEY(org,creator) REFERENCES membership(org,login))""",
]


# Migration 7. These two tables belong only to the live installation.
# Recovery copies start with no working reset token and a fresh backup key.
PROTECTION = [
    """CREATE TABLE owner_recovery (
        login TEXT PRIMARY KEY REFERENCES users(login),
        code_hash TEXT NOT NULL, expires BIGINT NOT NULL)""",
    """CREATE TABLE backup_key (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), encoded TEXT NOT NULL)""",
]

# Migration 8. Physical counts preserve posted orders, receipts and opening balances.
COUNTS = [
    """CREATE TABLE org_counts(
        org TEXT NOT NULL, id TEXT NOT NULL, sku TEXT NOT NULL,
        previous_qty BIGINT NOT NULL, counted BIGINT NOT NULL CHECK(counted>=0),
        delta BIGINT NOT NULL CHECK(delta<>0 AND delta=counted-previous_qty),
        unit_cost BIGINT NOT NULL CHECK(unit_cost>=0), value_change BIGINT NOT NULL,
        reason TEXT NOT NULL, creator TEXT NOT NULL, stamp TEXT NOT NULL,
        PRIMARY KEY(org,id), UNIQUE(org,id,sku),
        FOREIGN KEY(org,sku) REFERENCES org_catalog(org,sku),
        FOREIGN KEY(org,creator) REFERENCES membership(org,login))""",
    "CREATE INDEX counts_by_product ON org_counts(org,sku,stamp)",
    """CREATE TABLE org_count_losses(
        org TEXT NOT NULL, adjustment TEXT NOT NULL, sku TEXT NOT NULL,
        origin TEXT NOT NULL CHECK(origin IN ('Opening','Receipt','Count')),
        lot TEXT NOT NULL, units BIGINT NOT NULL CHECK(units>0), price BIGINT NOT NULL,
        PRIMARY KEY(org,adjustment,origin,lot),
        FOREIGN KEY(org,adjustment,sku) REFERENCES org_counts(org,id,sku))""",
    "CREATE INDEX losses_by_lot ON org_count_losses(org,sku,origin,lot)",
    """CREATE TABLE org_found_issues(
        org TEXT NOT NULL, job TEXT NOT NULL, sku TEXT NOT NULL, adjustment TEXT NOT NULL,
        units BIGINT NOT NULL CHECK(units>0), PRIMARY KEY(org,job,sku,adjustment),
        FOREIGN KEY(org,job,sku) REFERENCES org_requirements(org,job,sku),
        FOREIGN KEY(org,adjustment,sku) REFERENCES org_counts(org,id,sku))""",
    """CREATE VIEW stock_lots AS
      SELECT s.org,s.sku,s.origin,s.lot,s.price,s.recorded,s.order_id,
        s.balance-COALESCE((SELECT SUM(l.units) FROM org_count_losses l WHERE
          l.org=s.org AND l.sku=s.sku AND l.origin=s.origin AND l.lot=s.lot),0) AS remaining
      FROM (
        SELECT org,sku,'Opening' AS origin,'' AS lot,price,'' AS recorded,'' AS order_id,
               remaining AS balance FROM opening_lots
        UNION ALL
        SELECT r.org,r.sku,'Receipt',r.receipt_id,r.price,a.created_at,r.order_id,r.remaining
          FROM lot_balances r JOIN org_receipts a ON a.org=r.org AND a.id=r.receipt_id
        UNION ALL
        SELECT c.org,c.sku,'Count',c.id,c.unit_cost,c.stamp,'',
          c.delta-COALESCE((SELECT SUM(i.units) FROM org_found_issues i
          JOIN org_builds b ON b.org=i.org AND b.id=i.job
          WHERE i.org=c.org AND i.adjustment=c.id AND b.state='Completed'),0)
          FROM org_counts c WHERE c.delta>0 AND c.unit_cost>0
      ) s""",
]

# Migration 9. A payment reversal is recorded in the month of correction.
FINANCE = [
    """CREATE TABLE org_payment_reversals (
       org TEXT NOT NULL, payment TEXT NOT NULL, amount BIGINT NOT NULL CHECK(amount>0),
       dated TEXT NOT NULL, reason TEXT NOT NULL, creator TEXT NOT NULL,
       PRIMARY KEY(org,payment), FOREIGN KEY(org,payment) REFERENCES org_payments(org,id),
       FOREIGN KEY(org,creator) REFERENCES membership(org,login))""",
    "ALTER TABLE org_payroll ADD COLUMN deduction_rate INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE org_payroll ADD COLUMN rate_amount BIGINT NOT NULL DEFAULT 0",
]

# Migration 10. Keep the old header and invoice references intact. Line rows
# own the quantities and locked prices for both historical and new sales.
FULFILMENT = [
    """CREATE TABLE org_sale_lines (
        org TEXT NOT NULL, sale TEXT NOT NULL, position INTEGER NOT NULL,
        sku TEXT NOT NULL, units INTEGER NOT NULL CHECK(units>0),
        price BIGINT NOT NULL CHECK(price>0),
        PRIMARY KEY(org,sale,sku), UNIQUE(org,sale,position),
        FOREIGN KEY(org,sale) REFERENCES org_sales(org,id),
        FOREIGN KEY(org,sku) REFERENCES org_catalog(org,sku))""",
    """INSERT INTO org_sale_lines SELECT org,id,1,sku,units,price FROM org_sales""",
    """CREATE TABLE org_movements (
        org TEXT NOT NULL, id TEXT NOT NULL, sale TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('Dispatch','Return')),
        reason TEXT NOT NULL, creator TEXT NOT NULL, stamp TEXT NOT NULL,
        PRIMARY KEY(org,id), UNIQUE(org,id,sale),
        FOREIGN KEY(org,sale) REFERENCES org_sales(org,id),
        FOREIGN KEY(org,creator) REFERENCES membership(org,login))""",
    """CREATE TABLE org_movement_lines (
        org TEXT NOT NULL, movement TEXT NOT NULL, sale TEXT NOT NULL,
        sku TEXT NOT NULL, units INTEGER NOT NULL CHECK(units>0),
        PRIMARY KEY(org,movement,sku),
        FOREIGN KEY(org,movement,sale) REFERENCES org_movements(org,id,sale),
        FOREIGN KEY(org,sale,sku) REFERENCES org_sale_lines(org,sale,sku))""",
    """INSERT INTO org_movements SELECT org,'OLD-'||id,id,'Dispatch','',updated_by,updated_at
        FROM org_sales WHERE state='Dispatched'""",
    """INSERT INTO org_movement_lines SELECT org,'OLD-'||id,id,sku,units
        FROM org_sales WHERE state='Dispatched'""",
    "CREATE INDEX movements_by_sale ON org_movement_lines(org,sale,sku)",
    "CREATE INDEX lines_by_sku ON org_sale_lines(org,sku)",
    """CREATE VIEW sale_progress AS
       SELECT l.org,l.sale,l.position,l.sku,l.units,l.price,s.state,s.creator,
              COALESCE(x.sent,0) AS sent,COALESCE(x.returned,0) AS returned
       FROM org_sale_lines l JOIN org_sales s ON s.org=l.org AND s.id=l.sale
       LEFT JOIN (
           SELECT i.org,i.sale,i.sku,
             SUM(CASE WHEN m.kind='Dispatch' THEN i.units ELSE 0 END) AS sent,
             SUM(CASE WHEN m.kind='Return' THEN i.units ELSE 0 END) AS returned
           FROM org_movement_lines i JOIN org_movements m
             ON m.org=i.org AND m.id=i.movement
           GROUP BY i.org,i.sale,i.sku
       ) x ON x.org=l.org AND x.sale=l.sale AND x.sku=l.sku""",
    """CREATE TABLE org_customer_credits (
       org TEXT NOT NULL, id TEXT NOT NULL, bill TEXT NOT NULL, movement TEXT NOT NULL,
       dated TEXT NOT NULL, details TEXT NOT NULL, revenue BIGINT NOT NULL CHECK(revenue>0),
       cost BIGINT NOT NULL CHECK(cost>=0), cgst BIGINT NOT NULL, local_tax BIGINT NOT NULL,
       igst BIGINT NOT NULL, total BIGINT NOT NULL CHECK(total>0), creator TEXT NOT NULL,
       PRIMARY KEY(org,id), UNIQUE(org,movement),
       FOREIGN KEY(org,bill) REFERENCES org_bills(org,id),
       FOREIGN KEY(org,movement) REFERENCES org_movements(org,id),
       FOREIGN KEY(org,creator) REFERENCES membership(org,login))""",
    """CREATE TABLE org_refunds (
       org TEXT NOT NULL, id TEXT NOT NULL, bill TEXT NOT NULL, dated TEXT NOT NULL,
       amount BIGINT NOT NULL CHECK(amount>0), method TEXT NOT NULL, creator TEXT NOT NULL,
       PRIMARY KEY(org,id), FOREIGN KEY(org,bill) REFERENCES org_bills(org,id),
       FOREIGN KEY(org,creator) REFERENCES membership(org,login))""",
]


# Migration 11. SQLite cannot drop a unique constraint in place. Rebuild the
# invoice and its dependants together under the migration transaction. Keep
# the v10 declarations intact so restores pass through the original layout.
_BILL_TABLES = ("org_bills", "org_payments", "org_payment_reversals",
                "org_customer_credits", "org_refunds")


def delivery_schema():
    definitions = OFFICE + FINANCE + FULFILMENT
    sql = []
    for table in _BILL_TABLES:
        create = next(x for x in definitions if x.startswith("CREATE TABLE " + table))
        for name in _BILL_TABLES:
            create = create.replace(name, name + "_v11")
        extra = ""
        if table == "org_bills":
            create = create.replace(
                "PRIMARY KEY(org,id), UNIQUE(org,sale),",
                """dispatch TEXT, PRIMARY KEY(org,id), UNIQUE(org,dispatch),
                FOREIGN KEY(org,dispatch,sale) REFERENCES org_movements(org,id,sale),""",
            )
            extra = ", NULL"
        sql.extend([create, f"INSERT INTO {table}_v11 SELECT *{extra} FROM {table}"])
    sql.extend(f"DROP TABLE {name}" for name in reversed(_BILL_TABLES))
    sql.extend(f"ALTER TABLE {name}_v11 RENAME TO {name}" for name in _BILL_TABLES)
    return sql


DELIVERIES = delivery_schema() + [
    "CREATE UNIQUE INDEX full_order_bill ON org_bills(org,sale) WHERE dispatch IS NULL",
    "CREATE INDEX bills_for_order ON org_bills(org,sale)",
    """CREATE TABLE org_return_checks(
        org TEXT NOT NULL, movement TEXT NOT NULL, sale TEXT NOT NULL, dispatch TEXT,
        decision TEXT NOT NULL CHECK(decision IN ('Pending','Restocked','Damaged')),
        inspector TEXT, stamp TEXT, note TEXT NOT NULL DEFAULT '',
        PRIMARY KEY(org,movement),
        FOREIGN KEY(org,movement,sale) REFERENCES org_movements(org,id,sale),
        FOREIGN KEY(org,dispatch,sale) REFERENCES org_movements(org,id,sale),
        FOREIGN KEY(org,inspector) REFERENCES membership(org,login))""",
    "DROP VIEW sale_progress",
    """CREATE VIEW sale_progress AS
       SELECT l.org,l.sale,l.position,l.sku,l.units,l.price,s.state,s.creator,
              COALESCE(x.sent,0) AS sent,COALESCE(x.returned,0) AS returned,
              COALESCE(x.restocked,0) AS restocked
       FROM org_sale_lines l JOIN org_sales s ON s.org=l.org AND s.id=l.sale
       LEFT JOIN (
           SELECT i.org,i.sale,i.sku,
             SUM(CASE WHEN m.kind='Dispatch' THEN i.units ELSE 0 END) AS sent,
             SUM(CASE WHEN m.kind='Return' THEN i.units ELSE 0 END) AS returned,
             SUM(CASE WHEN m.kind='Return' AND COALESCE(c.decision,'Restocked')='Restocked'
                 THEN i.units ELSE 0 END) AS restocked
           FROM org_movement_lines i JOIN org_movements m
             ON m.org=i.org AND m.id=i.movement
           LEFT JOIN org_return_checks c ON c.org=m.org AND c.movement=m.id
           GROUP BY i.org,i.sale,i.sku
       ) x ON x.org=l.org AND x.sale=l.sale AND x.sku=l.sku""",
]


DAMAGE = [
    """CREATE TABLE org_damage_actions(
        org TEXT NOT NULL, id TEXT NOT NULL, movement TEXT NOT NULL, sku TEXT NOT NULL,
        outcome TEXT NOT NULL CHECK(outcome IN ('Repaired','Disposed')),
        units INTEGER NOT NULL CHECK(units>0), note TEXT NOT NULL,
        creator TEXT NOT NULL, stamp TEXT NOT NULL,
        PRIMARY KEY(org,id),
        FOREIGN KEY(org,movement) REFERENCES org_return_checks(org,movement),
        FOREIGN KEY(org,movement,sku) REFERENCES org_movement_lines(org,movement,sku),
        FOREIGN KEY(org,creator) REFERENCES membership(org,login))""",
    "CREATE INDEX damage_by_return ON org_damage_actions(org,movement,sku)",
    "DROP VIEW sale_progress",
    """CREATE VIEW sale_progress AS
       SELECT l.org,l.sale,l.position,l.sku,l.units,l.price,s.state,s.creator,
              COALESCE(x.sent,0) AS sent,COALESCE(x.returned,0) AS returned,
              COALESCE(x.restocked,0) AS restocked
       FROM org_sale_lines l JOIN org_sales s ON s.org=l.org AND s.id=l.sale
       LEFT JOIN (
           SELECT i.org,i.sale,i.sku,
             SUM(CASE WHEN m.kind='Dispatch' THEN i.units ELSE 0 END) AS sent,
             SUM(CASE WHEN m.kind='Return' THEN i.units ELSE 0 END) AS returned,
             SUM(CASE WHEN m.kind='Return' AND COALESCE(c.decision,'Restocked')='Restocked'
                 THEN i.units
                 WHEN m.kind='Return' AND c.decision='Damaged' THEN COALESCE(r.repaired,0)
                 ELSE 0 END) AS restocked
           FROM org_movement_lines i JOIN org_movements m
             ON m.org=i.org AND m.id=i.movement
           LEFT JOIN org_return_checks c ON c.org=m.org AND c.movement=m.id
           LEFT JOIN (
               SELECT org,movement,sku,CAST(SUM(units) AS INTEGER) AS repaired
               FROM org_damage_actions WHERE outcome='Repaired' GROUP BY org,movement,sku
           ) r ON r.org=i.org AND r.movement=i.movement AND r.sku=i.sku
           GROUP BY i.org,i.sale,i.sku
       ) x ON x.org=l.org AND x.sale=l.sale AND x.sku=l.sku""",
]
