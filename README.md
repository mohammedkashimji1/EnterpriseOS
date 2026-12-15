# EnterpriseOS

A local manufacturing workspace by Mohammed Kashimji. Track a purchase from order to receipt, compare the invoice with the agreed prices and quantities, and see how many finished units the available parts can support.

**Version 0.3.0 · Private development prototype · Fictional data only**

## Open without a server

Download the [private project ZIP](https://github.com/mohammedkashimji1/EnterpriseOS/archive/refs/heads/main.zip) while signed in to the owner account and extract it. Double-click **EnterpriseOS-Preview.html** in the extracted folder to explore a self-contained demo in your browser. You can try receiving 50 casters on PO-1041 and check the change in **Build planner**. The preview uses sample data in memory. Reloading restores the examples. It has no sign-in, database connection or external resources.

## Start the full app on Windows

The full app runs on the computer where you start it. The local address only works while that computer is awake and its server is running. For a fresh checkout, use Python 3.13 and Node.js 22 with npm and allow internet access to install dependencies on first launch. A new download has its own local data. To continue working with existing records, open the launcher from the original project folder.

Double-click **Start-EnterpriseOS.cmd**. The launcher opens [EnterpriseOS](http://127.0.0.1:8421/) when the server is ready. On a new checkout it installs the dependencies and builds the interface. Keep the terminal open while working. Use Ctrl+C to stop the app.

1. On the first launch, enter your name, a company name, a username and a password of at least 12 characters. Select **Create owner account**. Save your password securely. There is no self-service password recovery yet.
2. The launcher fills the one-time setup code. If you opened the address directly, reopen the launcher or enter the code from `.runtime/owner-setup.txt`. Keep it private. The default local setup removes the file after registration.
3. The first company contains the existing records or, on a fresh local installation, sample data for Aero Works. To start with empty records, use **Workspace** to create another company. Switch back to the first company to explore the demo.

Each database has its own owner and accounts. The app uses a local sign-in separate from GitHub. Only the first owner can self-register. Sessions expire after eight hours. You can change your password in **Workspace**.

## Access and companies

| Role | What the person can do |
| --- | --- |
| Owner | Run all workflows, create and rename companies, manage administrators and employees |
| Administrator | Run purchasing, receiving, planning and finance workflows, manage non-admin employees |
| Accountant | Inspect orders, record and review invoices, post and reverse purchase entries |
| Warehouse manager | Receive goods, complete reserved jobs and check quantities without prices |
| Product engineer | Manage bill of materials revisions, plan builds, reserve components and cancel reservations |

The server checks permissions and company membership for each request. Each company has its own orders, stock, designs, employees, journal and activity history. The owner can switch between companies. Usernames are unique across the installation.

In **Employees**, the owner or an authorised administrator can create a single-use activation code. It expires after 24 hours. No email is sent. For a test account, sign out and choose **I have an activation code** on the same installation. A new code invalidates the previous one. Saving a role or disabling access revokes the affected sessions. The activity panel shows the latest 100 recorded events for that company.

## Try a purchase from receipt to journal

Use the sample company as the owner. The following steps persist changes in the local demo.

1. In **Build planner**, select Aero task chair, revision A. The target of 200 chairs requires 1,000 casters. The warehouse has 950, enough for 190 chairs.
2. In **Purchase orders**, open **PO-1041**. The invoice covers 1,000 casters at ₹500 each. The 50 missing casters account for the ₹25,000 difference.
3. Choose **Record receipt**, enter a new receipt number such as GRN-1041-B and receive 50 units. Check the planner again. It should now support 200 chairs.
4. Open **Invoice review** and approve the matched invoice. Review and journal posting are separate actions. For a price mismatch, inspect **PO-1038**.
5. Open **Purchase journal**, choose **Review posting** for an approved invoice, check the debit and credit, then confirm. Alternatively, **INV-1037** is already approved in a fresh demo and can be posted for ₹25,000.
6. To undo a posting, choose **Reverse** and give a reason. The original and reversing entry remain in the journal. Each invoice can be posted once and reversed once. No payment is sent.

The purchase journal records equal amounts in inventory and accounts payable. Amounts use integer paise. Inventory quantity comes from receipts. Journal entries do not add or remove stock.

## Make a production order

1. Open **Production orders** in the sample company. Enter MO-1001 and reserve 10 Aero task chairs, revision A. The reservation holds 50 of the 950 casters and 10 each of the other three components. Available capacity drops from 190 chairs to 180. The planner also lets you send a feasible target to the reservation form.
2. Open **Inventory**. On hand is the received quantity less completed issues. Available is on hand less active reservations. Until the build is completed, 950 casters are on hand and 900 are available. Stock already allocated to other orders cannot be reserved twice.
3. Select **Complete** on the order and confirm. The build consumes all required parts in one transaction. Now 900 casters are on hand, all 900 are available, and the register shows 10 finished units. Expand the order for receipt lot references.
4. **Cancel** releases a reservation before completion. **Reverse** corrects an erroneous completion and restores the original receipt lots. Both require a reason. An owner or administrator can reverse a completion. Reversed and cancelled order numbers remain in history.

Each order stores its component requirements when reserved. The warehouse issues stock from the oldest recorded receipt first, including when an earlier delivery date was entered later. The component stock value follows the original lot prices. The register totals completed units by order. No production costs, labour, tax or finished goods journal entries are posted.

## Supplier delivery analysis

Record the actual delivery date on each receipt. The business calendar uses Indian Standard Time. A purchase counts as complete once every line has arrived. Its delivery date is the latest actual receipt date. Records predating date capture use the recorded date and display an asterisk. Open orders do not enter the on-time denominator. Average delay uses late completed orders only.

**Suppliers** distinguishes observed overdue days from forecasts. A local categorical naive Bayes classifier learns from the current company's eligible completed orders. Its inputs are supplier name and promised lead time in four bands (0–2, 3–7, 8–14, over 14 days). Legacy estimates and orders already past due at creation are excluded from training. A check on a past order can only use outcomes recorded before its creation day.

The prototype requires 20 eligible deliveries, at least three examples of each outcome and three deliveries for the supplier being scored. The model must beat the overall late rate on Brier score across at least five historical checks. These are development thresholds. The sample data is intentionally too small to qualify. A missing score is not a zero risk estimate. All estimates are advisory and never trigger inventory or accounting decisions.

## Project guidelines

Keep this repository private. Only the owner should have collaborator access. Get the owner's explicit approval before sharing source code or deploying a public preview. App employees have no GitHub permissions.

Use white and light grey surfaces, fine dividers, readable typography and restrained blue accents. Pair subtle status colours with descriptive labels. Check changes in the order table, production planner and role-specific views.

## Development

Tested with Python 3.13 and Node.js 22 on Windows x64. Open **EnterpriseOS.code-workspace** in VS Code. Choose **Terminal → Run Task** to start the app, rebuild the interface or run tests. The [standalone lesson](docs/lesson-01.md) only needs Python.

### Manual setup in PowerShell

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-postgres.txt
$env:NEXT_TELEMETRY_DISABLED = "1"
npm.cmd --prefix web ci --no-fund --no-audit
npm.cmd --prefix web run build
.venv\Scripts\python.exe local.py serve --open
```

Next.js exports static files to `web/out`. FastAPI serves the interface and API on the same local port. Rebuild and reload after interface changes. Restart the server after Python changes. The [offline API reference](http://127.0.0.1:8421/api/docs) and [OpenAPI JSON](http://127.0.0.1:8421/openapi.json) are available while the app is running.

### Database options

- **Local PostgreSQL 17** is configured on the original Windows x64 machine. For a new checkout, run the command below before first launch to install the local binaries. The launcher creates a cluster under `.runtime` on loopback port 55438 and uses a separate application role. Stop the app before stopping the database with `.venv\Scripts\python.exe local.py stop-db`.
- **SQLite** is the fallback on a new checkout. Run `.venv\Scripts\python.exe local.py serve --open --sqlite` to select it explicitly. Records live in `data/enterpriseos.db`.
- **External PostgreSQL** uses `ENTERPRISEOS_DB` with a SQLAlchemy postgresql+psycopg URL. Use a dedicated development database with schema creation privileges. Sample data requires an explicit `ENTERPRISEOS_DEMO=1` on this database.

```powershell
npm.cmd install --prefix .runtime --ignore-scripts --no-fund --no-audit @embedded-postgres/windows-x64@17.12.0-beta.19
```

Keep local databases, runtime files and credentials out of Git. Switching databases does not transfer data. Back up local data before upgrading. At startup, migration 2 copies the original business records into the first company and retains the original tables as an upgrade snapshot. Subsequent writes use the company-specific tables. Migration 3 adds delivery dates, production orders, component commitments and receipt lot issues. It leaves existing receipt quantities intact.

### Checks

```powershell
.venv\Scripts\python.exe local.py test
.venv\Scripts\python.exe local.py test --sqlite
npm.cmd --prefix web run check
```

Tests cover three-way matching, partial and concurrent deliveries, immutable revisions, migration, owner registration, access control, company isolation, session revocation, offline docs and journal reversals. Local PostgreSQL tests use temporary schemas. Tests use SQLite on a machine without local PostgreSQL unless `ENTERPRISEOS_TEST_POSTGRES` points to a dedicated test database.

The read-only GitHub Actions workflow runs on relevant pushes to develop. It checks SQLite, a temporary PostgreSQL cluster, TypeScript, the production build and Chrome workflows using fictional data. It does not deploy the app.

## Limits and next milestones

The app runs on loopback and is intended for fictional data on a trusted development machine. It supports one final invoice per order and a two-account purchase journal. It has no payment processing, taxes, supplier returns, invoice replacement, period close or full general ledger. The planner checks material availability only.

1. Add production costing and a finished-goods stock register.
2. Support invoice corrections, supplier returns and reconciliation.
3. Evaluate delivery risk on representative historical orders before relying on it operationally.
