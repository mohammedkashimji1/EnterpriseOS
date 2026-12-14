# EnterpriseOS

A local manufacturing workspace by Mohammed Kashimji. Track a supplier order from purchase through delivery, see whether its invoice matches, and calculate how many finished units the received parts can support.

**Version 0.1 · Single-user development prototype · Fictional data only**

## Try the demo

On the configured Windows machine, double-click **Start-EnterpriseOS.cmd**. The launcher opens [the dashboard](http://127.0.0.1:8421) when the local server is ready. On a new Windows checkout it first installs Python dependencies and builds the web app. A new checkout defaults to SQLite unless you set up PostgreSQL below.

1. In **Build planner**, select Aero task chair, revision A. The target of 200 chairs requires 1,000 casters. The warehouse has 950, enough for 190 chairs.
2. Open **Purchase orders** and select **PO-1041**. The invoice covers 1,000 casters at ₹500 each. The difference between the bill and received value is ₹25,000.
3. Choose **Record receipt**. Enter a new receipt number such as GRN-1041-B and a quantity of 50. Save it.
4. Check the planner again. The target is feasible. The invoice is ready for a human review. Confirming a review only records that decision.
5. Inspect **PO-1038** for a different issue. The full shipment arrived but the invoice price is higher than the agreed unit price.

These actions change the demo data. Restarting preserves your work. For a separate dataset, stop the app and run the SQLite command below if you normally use PostgreSQL.

## Project guidelines

Keep this repository private. Only the owner should have collaborator access. Get the owner's explicit approval before sharing the source or deploying a public preview.

Use white and light grey surfaces, fine dividers, readable typography and restrained blue accents. Keep status colours subtle and pair them with descriptive text. Check changes on both the order table and the production planner.

## Development

Tested with Python 3.13 and Node.js 22 on Windows x64. Open **EnterpriseOS.code-workspace** in VS Code. Run **Terminal → Run Task** for startup, web rebuilds or tests. The original [standalone lesson](docs/lesson-01.md) still works with Python alone.

### Manual setup in PowerShell

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-postgres.txt
npm.cmd --prefix web ci
npm.cmd --prefix web run build
.venv\Scripts\python.exe local.py serve --open
```

The Next.js frontend exports static files to `web/out`. FastAPI serves the UI and API on the same local port. Rebuild after front-end changes and reload the page. Restart the server after Python changes. Stop the terminal process with Ctrl+C.

### Database options

- **Local PostgreSQL 17 on Windows x64** is configured on the original development machine. To reproduce it on a new checkout, run the command below before starting the app. The launcher detects the installed binaries, creates a private cluster in `.runtime`, and uses the local port 55438. First initialisation can take several minutes. App credentials are separate from the cluster administrator. Stop the app before stopping this database with `.venv\Scripts\python.exe local.py stop-db`.
- **SQLite** is available via `.venv\Scripts\python.exe local.py serve --sqlite`. It stores data in `data/enterpriseos.db`.
- **External PostgreSQL** can be configured using the `ENTERPRISEOS_DB` environment variable with a SQLAlchemy URL using the postgresql+psycopg driver. Use a dedicated empty development database with schema creation privileges. No example data is inserted on external databases unless you explicitly set `ENTERPRISEOS_DEMO=1`.

```powershell
npm.cmd install --prefix .runtime --ignore-scripts --no-fund --no-audit @embedded-postgres/windows-x64@17.12.0-beta.19
```

Never commit the local runtime or credentials. Switching databases does not transfer their contents. Migrations in `backend/db.py` run automatically at startup.

### Tests and API

```powershell
.venv\Scripts\python.exe local.py test
.venv\Scripts\python.exe local.py test --sqlite
npm.cmd --prefix web run check
```

Eight tests cover the original standalone matching example. Six integration tests run against the selected test database. Local PostgreSQL tests use temporary schemas. External tests default to SQLite unless `ENTERPRISEOS_TEST_POSTGRES` is set to a dedicated test database. The API schema is at [OpenAPI JSON](http://127.0.0.1:8421/openapi.json) and [interactive API docs](http://127.0.0.1:8421/api/docs).

| Area | Implementation |
| --- | --- |
| Purchasing | Multi-line orders, supplier and SKU registration, due dates, search and CSV export |
| Deliveries | Partial receipts, outstanding units, duplicate protection and transaction rollback |
| Inventory | Received and inbound quantities, valued in INR at agreed prices |
| Product engineering | Immutable bill of materials revisions, capacity and parts shortages |
| Finance | One final invoice per order, per-line three-way match and recorded review |
| Data | SQLAlchemy transactions and versioned migrations for PostgreSQL and SQLite |

## Limits and next milestones

The prototype binds to loopback only. It has no login or company isolation. The displayed profile is a label. Use sample data only. A receipt increases stock. There is no consumption, reservation, return, tax, freight allocation, payment, journal or invoice correction workflow. The planner considers material availability only. Review decisions are local records.

1. Add authenticated users, organisation isolation, warehouse and finance roles, correction history and access-control tests.
2. Add production orders, stock reservations, consumption and reversals. Record promised and actual shipment dates.
3. Add reviewed, balanced accounting entries and accountant-validated reconciliation rules.
4. Evaluate supplier delay predictions on historical shipments with a time-based split and a simple baseline. Keep price and quantity checks deterministic.
