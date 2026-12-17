# EnterpriseOS

A local manufacturing and sales workspace by Mohammed Kashimji. Manage your catalogue, plan builds, cost completed batches and book finished products for customers.

**Version 0.5.0 · Private local development build**

## Explore the older offline sample

Download the [private project ZIP](https://github.com/mohammedkashimji1/EnterpriseOS/archive/refs/heads/main.zip) while signed in to the owner account and extract it. Double-click **EnterpriseOS-Preview.html** in the extracted folder to explore a self-contained demo in your browser. You can try receiving 50 casters on PO-1041 and check the change in **Build planner**. The preview uses sample data in memory. Reloading restores the examples. It has no sign-in, database connection or external resources.

## Start the full app on Windows

The full app runs on the computer where you start it. The local address only works while that computer is awake and its server is running. For a fresh checkout, use Python 3.13 and Node.js 22 with npm and allow internet access to install dependencies on first launch. A new download has its own local data. To continue working with existing records, open the launcher from the original project folder.

Double-click **Start-EnterpriseOS.cmd**. The launcher opens [EnterpriseOS](http://127.0.0.1:8421/) when the server is ready. On a new checkout it installs the dependencies and builds the interface. Keep the terminal open while working. Use Ctrl+C to stop the app.

1. On the first launch, enter your name, a company name, a username and a password of at least 12 characters. Select **Create owner account**. Save your password securely. There is no self-service password recovery yet.
2. The launcher fills the one-time setup code. If you opened the address directly, reopen the launcher or enter the code from `.runtime/owner-setup.txt`. Keep it private. The default local setup removes the file after registration.
3. New installations start empty. Existing local records stay in the first company. Use **Workspace → New company** to start a separate empty business or choose **Training** to load examples. Name the training company distinctly. Training records stay separate from other companies.

Each database has its own owner and accounts. The app uses a local sign-in separate from GitHub. Only the first owner can self-register. Sessions expire after eight hours. You can change your password in **Workspace**.

## Start with your products

1. As the owner or administrator, open **Products → Add product**. Use a unique SKU and enter the product name, unit, category, description, opening quantity and minimum level. All quantities use whole units. Zero disables the low-stock alert. Review opening figures before saving. You can subsequently change the description, category, minimum and selling price. SKU, name, type, unit and opening figures stay fixed for stock history.
2. For a **Component**, enter the unit cost in rupees when recording opening stock. This quantity can be used immediately in a design. Purchasing and receiving record subsequent supply. Opening stock is used first and creates no purchase invoice.
3. For a **Finished product**, set a selling price. Enter existing units as opening stock, excluding any units already recorded as completed builds. Use the exact model name in **Build planner → New revision** to connect new production. One finished SKU pools all revisions of that model. The model name is case-sensitive.
4. For bulk entry, choose **Products → Import CSV**, download the blank template and save a UTF-8 CSV with the original header. Enter up to 500 new rows per file, at most 500 KB. Check the preview and confirm. Errors reject the entire file. Existing products stay unchanged.

```csv
sku,name,kind,unit,category,description,opening,opening_cost_inr,price_inr,minimum
WOOD-1,Oak board,Component,pcs,Materials,Oak panel,10,125.50,,3
DSK-1,Oak desk,Finished,pcs,Office,Two drawers,4,,6500,1
```

## Book and dispatch

Open **Sales orders → New sales order**, enter a reference and customer, then select one finished SKU and a quantity. Booking holds available stock at the current catalogue price. It does not reduce physical on-hand quantities. Cancelling an open order requires a reason and releases the reservation. Dispatch confirms physical shipment of the whole order and cannot be undone in this version. Production reversals cannot leave booked or dispatched orders short.

**Products** shows current balances. **Finished goods** shows production history and batch costs before dispatch. **Dashboard** shows open and dispatched order values and production costs for the current company, filtered by access. These amounts do not represent payments or profit. Business records stay in the local database. Do not commit company files, setup keys or databases to GitHub.

## Access and companies

Choose **Use my assigned role** at sign-in, or select the role assigned by your employer. The server checks credentials and membership. Selecting a different title cannot elevate access.

| Role | What the person can do |
| --- | --- |
| Owner | Run all workflows, create and rename companies, manage administrators and employees |
| Administrator | Manage products, sales, dispatch, purchasing, receiving, planning and finance, manage non-admin employees |
| Accountant | Inspect orders, record and review invoices, post and reverse purchase entries |
| Warehouse manager | Receive goods, complete reserved jobs, dispatch sales and check quantities without prices |
| Salesperson | View finished products and sale prices, book orders, view and cancel own open orders |
| Factory manager | Plan, reserve, complete and cancel builds, receive and return materials, dispatch orders, view quantities without prices |
| Product engineer | Manage bill of materials revisions, plan builds, reserve components and cancel reservations |

The server checks permissions and company membership for each request. Each company has its own orders, stock, designs, employees, journal and activity history. The owner can switch between companies. Usernames are unique across the installation.

In **Employees**, the owner or an authorised administrator can create a single-use activation code. It expires after 24 hours. No email is sent. For a test account, sign out and choose **I have an activation code** on the same installation. A new code invalidates the previous one. Saving a role or disabling access revokes the affected sessions. The activity panel shows the latest 100 recorded events for that company.

## Try a purchase from receipt to journal

Create or switch to the training company as the owner. The following steps persist changes in the local demo.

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

Each order stores its component requirements when reserved. After using opening balances, the warehouse issues stock from the oldest recorded receipt first, including when an earlier delivery date was entered later. The component stock value follows the original lot prices. The register totals completed units by order. Use **Finished goods → Add costs** to record batch labour and overhead. Material cost comes from actual lots. Revisions retain their history. Batch costs do not post journal entries. **Supplier returns** supports physical returns and full supplier credits. **Reconciliation** compares net receipts with the purchase journal and tracks material balances separately.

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

Keep local databases, runtime files and credentials out of Git. Switching databases does not transfer data. Back up local data before upgrading. At startup, migration 2 copies the original business records into the first company and retains the original tables as an upgrade snapshot. Subsequent writes use the company-specific tables. Migration 3 adds delivery dates, production orders, component commitments and receipt lot issues. It leaves existing receipt quantities intact. Migration 4 adds production costs, supplier returns and credits. Migration 5 adds roles, products, opening balances and sales orders. Existing component SKUs are carried forward.

### Checks

```powershell
.venv\Scripts\python.exe local.py test
.venv\Scripts\python.exe local.py test --sqlite
npm.cmd --prefix web run check
```

Tests cover three-way matching, partial and concurrent deliveries, immutable revisions, migration, owner registration, access control, company isolation, session revocation, offline docs and journal reversals. Local PostgreSQL tests use temporary schemas. Tests use SQLite on a machine without local PostgreSQL unless `ENTERPRISEOS_TEST_POSTGRES` points to a dedicated test database.

The read-only GitHub Actions workflow runs on relevant pushes to develop. It checks SQLite, a temporary PostgreSQL cluster, TypeScript, the production build and Chrome workflows using fictional data. It does not deploy the app.

## Limits and next milestones

This is a private, single-computer prototype. Different employees sign in on the same installation. A separate checkout has a separate database. Back up the original database before an upgrade. Validate against a copy of your records before relying on the system. The older HTML demonstration is independent and resets on refresh.

The app supports whole-unit quantities, single-product sales orders, one final supplier invoice per purchase, and a two-account purchase journal. The planner checks material availability. Dispatch records shipment without sales invoicing, tax, payment collection or cost-of-sales accounting.

1. Add tested backup and restore, account recovery and audited stock corrections.
2. Support multiple sales lines, partial dispatch, customer returns, invoices and payment reconciliation.
3. Evaluate supplier delay estimates against representative historical orders and review access controls before any network deployment.
