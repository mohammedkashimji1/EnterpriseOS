# EnterpriseOS

[![EnterpriseOS checks](https://github.com/mohammedkashimji1/EnterpriseOS/actions/workflows/checks.yml/badge.svg?branch=develop)](https://github.com/mohammedkashimji1/EnterpriseOS/actions/workflows/checks.yml)

**[Try the live demo](https://enterpriseos-mk.vercel.app)** · [Host a private workspace](docs/hosting.md) · [Install on Windows](#run-the-full-app-on-windows) · [Operations guide](docs/guide.md) · [Sample catalogues](docs/samples/)

EnterpriseOS is a local-first enterprise resource planning (ERP) application for small manufacturers. It connects purchasing, inventory, production, sales, GST billing and payroll in one workspace. It was built by [Mohammed Kashimji](https://github.com/mohammedkashimji1).

A factory with 950 casters can build 190 chairs if each chair needs five. What happens when a customer asks for 200? EnterpriseOS shows the shortage, tracks the missing delivery, updates build capacity and flags the supplier invoice until the quantities match. Sales and warehouse staff can then see which units are still available to promise.

## Choose a workspace

| Mode | Where records live | Access |
| --- | --- | --- |
| [Public demo](https://enterpriseos-mk.vercel.app) | Sample data in one browser tab | Anyone can switch roles. Reload to reset. |
| [Windows app](#run-the-full-app-on-windows) | Local SQLite or PostgreSQL | Sign in on the installation computer. |
| [Hosted pilot](docs/hosting.md) | Separate PostgreSQL database with optional encrypted backups to private Blob storage | An owner claims the deployment with a private setup code. Employees need invitations. |

The hosted pilot has its own deployment. The public demo never accesses your company database. Start with fictional records and verify the restore procedure before depending on stored data.

## Try the live demo

Open **[EnterpriseOS in your browser](https://enterpriseos-mk.vercel.app)**. No installation or account is required. The demo starts with a fictional company called Aero Works. Use sample data only. Changes stay in the current tab and disappear on reload.

| Try this | What to look for |
| --- | --- |
| Open **Products → Upload catalogue** and choose **Furniture (10)** or **LED lighting (10)**. | Review five components and five finished products. Confirm the import, then try the same catalogue again to see duplicate SKU detection. |
| Switch to **Salesperson** and book an order for an in-stock finished product. | Available stock drops when the order reserves units. Cancel the booking and check that the units become available again. |
| Switch to **Factory manager** and open **Production orders**. | Reserve parts and complete a build. See quantities without cost or price data. |
| Switch back to **Owner** and open **Workspace → New company**. | Start an empty catalogue without changing the original company's stock. |

The [standalone demo](docs/index.html) runs entirely in the browser. Its role switcher illustrates different views. The Windows application adds persistent data, employee sign-in, server-enforced permissions, billing, payroll, supplier analysis and recovery tools. The hosted demo has no connection to your installation.

## What the full application does

| Area | Workflow |
| --- | --- |
| Product catalogue | Create components and finished goods. Record SKUs, units, categories, descriptions, opening balances, costs, prices and minimum quantities. Transfer catalogue definitions between companies. |
| Purchasing | Receive partial deliveries, compare the purchase order with goods receipts and the supplier invoice, review discrepancies, then post or reverse balanced journal entries. |
| Inventory | Track on-hand, reserved and available quantities. Investigate low stock and record physical count corrections with the operator, reason and affected lots. |
| Production | Maintain bill of materials revisions, calculate build capacity, reserve parts, complete jobs and trace material costs to finished batches. |
| Sales and fulfilment | Book up to 20 product lines per order. Dispatch in stages, track the balance, inspect returns and record repair or disposal decisions. |
| Billing and accounts | Issue GST invoices by order or dispatch. Record payments, reversals, credit notes and refunds. Export the monthly GST sales register. |
| People and reporting | Manage attendance, payroll and expenses. Review monthly profit and loss, outstanding invoices and activity history. |
| Administration | Keep companies separate, invite employees with single-use codes, review role permissions, end sessions and create encrypted backups. |

### Supplier forecasts and local search

- **Delivery risk** uses a categorical naive Bayes classifier trained on eligible completed purchases for the current company. It considers supplier and promised lead time. Historical checks only use information that was available at the time.
- **Delivery dates** use recent median delays. The app recommends a planning allowance only after enough historical checks show that it improves date accuracy both overall and recently. Try 60 example orders or use the [delivery history template](web/public/enterpriseos-delivery-history.csv).
- **Ask AI** opens a read-only chat from any workspace. Try “What should I do first?”, “Which items have low stock?” or “Can we build 200 chairs?” in Aero Works, then ask “What about 210?”. Use a SKU or order ID to check a specific record. Each report links to its source screen. The full app also offers a larger **Ask EnterpriseOS** view and permission-checked financial reports.

The assistant matches English questions locally with TF-IDF and looks up records or documented steps. Ask two questions together, such as “Which items have low stock? And which deliveries are overdue?” Each answer links to its own source. On supported devices, an optional browser model can propose up to two permitted questions for confirmation. The model download starts only when you request it. It cannot supply facts, execute actions or access the database. No cloud AI key is needed. This assistant can misunderstand wording and cannot verify general knowledge, predictions or arbitrary date ranges. Check source records before making decisions. [See examples and limits](docs/guide.md#ask-ai).

## Employee roles

The server checks both role permissions and company membership on each request. The table summarises the main responsibilities of each role.

| Role | Typical access |
| --- | --- |
| Owner | All workflows, company and employee management, recovery and backups |
| Administrator | Operations, contacts, billing, payroll, reports and non-admin employee accounts |
| Accountant | Purchase entries, billing, credits, payments, refunds, payroll and financial reports |
| Factory manager | Production planning and completion, material receipts and returns, dispatch and quantities without prices |
| Warehouse manager | Goods receipts, reserved builds, dispatch, customer returns and quantities without prices |
| Salesperson | Finished products, selling prices, own orders and cancellation of eligible bookings |
| Product engineer | Bill of materials revisions, build planning and component reservations |

## Run the full app on Windows

Use **Windows x64, Python 3.13 and Node.js 22 with npm**. The first launch from source needs internet access to install dependencies.

1. [Download the source ZIP](https://github.com/mohammedkashimji1/EnterpriseOS/archive/refs/heads/main.zip) and extract it, or clone the repository with the commands below.
2. Double-click **Start-EnterpriseOS.cmd**. Keep the terminal open while using the app. The launcher opens [127.0.0.1:8421](http://127.0.0.1:8421/) once the interface and database are ready.
3. Enter the owner and company details. Choose a password of at least 12 characters. The launcher supplies the one-time setup code on a new installation.
4. Save the owner recovery code and backup key separately. Use **Workspace → New company → Training** to explore the sample factory, or work in the empty company with your own records.
5. Press **Ctrl+C** in the terminal to stop the server. Reopen the same installation to return to your saved data.

```powershell
git clone https://github.com/mohammedkashimji1/EnterpriseOS.git
cd EnterpriseOS
.\Start-EnterpriseOS.cmd
```

A prebuilt Windows package is available from successful [GitHub Actions runs](https://github.com/mohammedkashimji1/EnterpriseOS/actions/workflows/checks.yml) while the artifacts are retained. See the [installation and upgrade instructions](docs/guide.md#start-the-full-app-on-windows) before updating an existing installation.

### Import your products

In **Products → Upload catalogue**, check the destination company, review the parsed records and confirm. The importer adds new products. It rejects duplicate SKUs and invalid rows. To change an existing item, edit its product record.

| Format | Limits per file |
| --- | --- |
| UTF-8 CSV or JSON | 500 products, 500 KB |
| SQLite with a plain `products` table | 500 products, 5 MB, installed application only |

Start with the [blank CSV](web/public/enterpriseos-products.csv), [furniture catalogue](docs/samples/Furniture.csv) or [LED lighting catalogue](docs/samples/LED-Lighting.csv). For other database engines, export the product rows to CSV or JSON. See the [field guide](docs/guide.md#start-with-your-products) for accepted names and price rules.

```csv
sku,name,kind,unit,category,description,opening,opening_cost_inr,price_inr,minimum
FUR-C02,Steel leg,Component,pcs,Hardware,Black powder coat,12,240,,16
FUR-F01,Double-drawer oak desk,Finished,pcs,Desks,Two drawers,8,,6499,3
```

## Architecture and development

| Layer | Implementation |
| --- | --- |
| Interface | Next.js, React and TypeScript in [web/app](web/app). The production build exports static assets to `web/out`. |
| Application | [FastAPI](backend/app.py) serves the dashboard and API on the same local port. [local.py](local.py) handles startup and database selection. |
| Persistence | SQLAlchemy with SQLite for a standard checkout, or optional PostgreSQL. The [database guide](docs/guide.md#database-options) explains configuration and migrations. |
| Testing | Python unittest, TypeScript checks and Playwright browser tests in [tests](tests). The [workflow](.github/workflows/checks.yml) runs on relevant changes to `develop`. |

While the app is running, open the [API reference](http://127.0.0.1:8421/api/docs) or [OpenAPI schema](http://127.0.0.1:8421/openapi.json). For a manual installation, follow the [PowerShell setup](docs/guide.md#manual-setup-in-powershell).

After installing dependencies, run these checks from the project root.

```powershell
.venv\Scripts\python.exe local.py test --sqlite
npm.cmd --prefix web run check
```

Continuous integration also runs the backend suite against a temporary PostgreSQL cluster, builds the dashboard, exercises browser workflows with disposable data and verifies the Windows package. The public demo has desktop and mobile checks for catalogue imports, sales reservations, role changes, production, dispatch and reset.

## Data protection and operating limits

- Keep the desktop API bound to loopback. For the hosted pilot use the dedicated entry point and a separate database. Never expose the desktop launcher to the internet.
- Keep databases, exports, recovery codes, backups and credentials out of source control. Use fictional data in issue reports. Test recovery in a separate folder before relying on a backup.
- Stock uses whole units. The purchase journal records inventory and accounts payable. Payments and tax records are tracked in the selected workspace. Bank transfers and government tax filing happen outside the application.
- Supplier estimates depend on historical records. Review recent accuracy before using them to plan deliveries.

For the complete procedures, see [backup and recovery](docs/guide.md#back-up-and-recover), [purchase matching](docs/guide.md#try-a-purchase-from-receipt-to-journal), [production orders](docs/guide.md#make-a-production-order) and [returns and credits](docs/guide.md#credit-a-customer-return).
