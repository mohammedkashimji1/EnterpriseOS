# EnterpriseOS installation and operations guide

[Project overview](../README.md) · [Interactive demo](https://enterpriseos-mk.vercel.app) · [Product samples](samples/)

This guide covers the Windows installation of EnterpriseOS 1.1.0. See [Hosting and recovery](hosting.md) for the optional PostgreSQL pilot. Use the browser demo to try workflows with fictional records. Install the Windows application to save your own business data.

## Start the full app on Windows

For a fresh install without a local frontend build, sign in to GitHub, open a successful [EnterpriseOS checks](https://github.com/mohammedkashimji1/EnterpriseOS/actions/workflows/checks.yml) run and download its **EnterpriseOS-Windows** artifact while available. Extract it to a new folder and open **Start-EnterpriseOS.cmd**. Python 3.13 and internet access for Python dependencies are needed on first use. The package includes the tested dashboard and no business data. A new folder starts a separate installation.

For an existing installation, back up the database before updating. Use the matching **enterpriseos-web** artifact with the same release of the source code. In the project directory run `.venv\Scripts\python.exe -m backend.dashboard --archive PATH_TO_ZIP --sha256 DIGEST` using the SHA-256 value from that run. The installer checks the archive and saves the previous build under `.runtime/dashboards`. The launcher checks the dashboard version and assets before startup. **/api/ready** returns success only when the interface and database are ready.

Use the existing project folder to keep working with your data. For a fresh installation, download and extract the [project ZIP](https://github.com/mohammedkashimji1/EnterpriseOS/archive/refs/heads/main.zip).

The full app runs on the computer where you start it. The local address only works while that computer is awake and its server is running. For a fresh checkout, use Python 3.13 and Node.js 22 with npm and allow internet access to install dependencies on first launch. A new download has its own local data.

Double-click **Start-EnterpriseOS.cmd**. The launcher opens [EnterpriseOS](http://127.0.0.1:8421/) when the server is ready. On a new checkout it installs the dependencies and builds the interface. Keep the terminal open while working. Use Ctrl+C to stop the app.

1. On the first launch, enter your name, a company name, a username and a password of at least 12 characters. Select **Create owner account**. Save your password securely. Once signed in, save the two separate recovery items below.
2. The launcher fills the one-time setup code. If you opened the address directly, reopen the launcher or enter the code from `.runtime/owner-setup.txt`. Keep it private. The default local setup removes the file after registration.
3. New installations start empty. Existing local records stay in the first company. Use **Workspace → New company** to start a separate empty business or choose **Training** to load examples. Name the training company distinctly. Training records stay separate from other companies.

Each database has its own owner and accounts. The app uses a local sign-in separate from GitHub. Only the first owner can self-register. Sessions expire after eight hours. You can change your password in **Workspace**.

## Check your setup

The owner can open **Dashboard → Setup checklist**. Select a row to open Products, Contacts, Employees, Workspace or Backups. The checklist shows what is recorded locally. It cannot confirm that opening stock is accurate, credentials have been stored safely or a backup is available off the computer.

- A new business can start with only the owner. Review pending and expired invitations before handing access to staff.
- Set up the seller profile if you issue invoices. Open **Workspace** to generate an owner recovery code and save it privately.
- Companies created with **Training** are marked in the company picker, on the dashboard and in catalogue uploads. The marker persists after renaming. Use an empty company for business records.
- A daily backup applies to the installation. Verify the snapshot to check that it includes the selected company. Create a new one after importing products or entering important records.

## Protect your owner account and backups

Only the owner can perform these actions. Each requires the current password. The secret disappears from the screen after one minute or when you select **Hide**.

1. In **Workspace → Owner recovery**, select **Generate recovery code** and save it privately. It works once for 90 days. Generating another code or changing your password invalidates it. If locked out, choose **Recover owner account** at sign-in. Enter your username, the code and a new password. All existing owner sessions are revoked. Sign in again and generate a replacement code.
2. In **Backups → Show backup key**, save the 64-character key in a password manager separate from your database and backup files. You can view this same key again with your password while the original database is available. A password change leaves the backup key unchanged. If the database and key are both lost, the encrypted files cannot be opened.

The recovery code resets an owner's login. The backup key opens snapshots. Neither can replace the other. A restored copy has its own key and no active recovery codes.

## Start with your products

If you see training orders, sign in as owner and open **Workspace → New company**. Choose **Empty · add my own products** and select **Create company**. Confirm the company name at the top. The original company remains available in **Workspace → Active company**.

1. As the owner or administrator, open **Products → Add product**. Use a unique SKU and enter the product name, unit, category, description, opening quantity and minimum level. All quantities use whole units. Zero disables the low-stock alert. Review opening figures before saving. You can subsequently change the description, category, minimum and selling price. SKU, name, type, unit and opening figures stay fixed for stock history.
2. For a **Component**, enter the unit cost in rupees when recording opening stock. This quantity can be used immediately in a design. Purchasing and receiving record subsequent supply. Opening stock is used first and creates no purchase invoice.
3. For a **Finished product**, set a selling price. Enter existing units as opening stock, excluding any units already recorded as completed builds. Use the exact model name in **Build planner → New revision** to connect new production. One finished SKU pools all revisions of that model. The model name is case-sensitive.
4. Choose **Products → Upload catalogue**. Check the destination company, choose a file and review the rows, quantities, costs and prices. The search box filters the preview only. Confirm the entire file and select **Import products**. After a refresh the products remain in the same company. Imports only add new SKUs. A duplicate SKU, duplicate finished product name or invalid row rejects the entire file.

### Upload options

| File | Preparation | Maximum |
| --- | --- | --- |
| CSV | Use the [blank template](../web/public/enterpriseos-products.csv) or save an Excel sheet as UTF-8 CSV. | 500 KB |
| JSON | Supply an array of products or a JSON object with a `products` array. | 500 KB |
| SQLite | Use a standalone copy containing a plain `products` table. Python must support SQLite deserialization. | 5 MB |

All formats allow up to 500 new products per file. Use the column names below. Column order can vary. SKU, name and kind are required. The importer also understands common headings such as Product code, Product name, Type, Opening stock, Selling price and Unit cost. Use INR and up to two decimal places for prices and costs. Remove extra columns and export only product data. For MySQL, PostgreSQL or another system, export the product columns to CSV or JSON.

The local app reads the selected file and imports product records. It never installs a replacement database or runs a SQL dump. Use **Backups** for full EnterpriseOS recovery. Keep real catalogues and databases out of GitHub.

A CSV with one component and one finished product looks like this.


```csv
sku,name,kind,unit,category,description,opening,opening_cost_inr,price_inr,minimum
WOOD-1,Oak board,Component,pcs,Materials,Oak panel,10,125.50,,3
DSK-1,Oak desk,Finished,pcs,Office,Two drawers,4,,6500,1
```

### Reuse product details in another company

Owners and administrators can open **Products → Export catalogue**. Download each JSON file and switch to the destination company. In **Products → Upload catalogue**, check the company and preview before importing. The export includes all listed products, even with a search or filter active. Each file fits the 500-product and 500 KB upload limits. Check for existing SKUs first. An import only adds new products.

The files contain names, SKUs, units, product types, categories, descriptions, minimum quantities and finished selling prices. Store them privately. Stock, costs, orders and contacts stay with the original company. Imported products start with zero opening stock. Use a verified physical count to record the new company's own stock. Use **Backups** for a full recovery copy.

## Correct a physical count

As owner or administrator, open **Products → Count stock** on the relevant row. Include reserved units in the physical total. Give the count a unique reference and a reason. If extra components are found, enter their verified unit cost. Review the difference before saving. A count cannot reduce stock below reservations. If the balance changed during counting, refresh and recount.

Open **Count stock** again for the original balance, new balance, operator, date, reason and affected component lots. To correct a mistake, record a fresh count. Each entry stays in the history. Component shortages draw from the oldest available lots. Extra components form a separately valued lot. Inventory, planning, sales availability and reconciliation reflect the new balances. Finished product counts change quantities only. Corrections do not create invoices, purchase journal entries or P&L expenses.

## Book and dispatch

1. Choose **Sales orders → New sales order**. Enter a unique reference and the customer’s name. Select a finished product and quantity. Use **Add product line** for up to 20 distinct products per order. Combine repeated SKUs in one line.
2. Check the quantities and prices before booking. All lines reserve stock together. If a price or available quantity has changed, refresh and review the order. Booking leaves physical stock unchanged. To cancel an unshipped, uninvoiced order, enter a reason to release its reservations.
3. When goods leave, select **Dispatch**. Enter only the quantities leaving now. Set any line you are skipping to zero. **Confirm dispatch** deducts the shipment from stock. The remaining quantities stay reserved and the order shows **Partial** until all lines have shipped.
4. For received goods choose **Record return**, select the original dispatch and enter quantities and a reason. Choose **Saleable** to restore stock immediately. Choose **Damaged or uncertain** to hold stock outside availability. Enter separate returns for different conditions. Returned units stay in shipment history and do not reopen a dispatch.
5. Owners, administrators and factory or warehouse managers can open **Sales orders → Returns awaiting inspection**. Choose **Inspect return**, check the goods, enter a note and confirm one outcome for the entire return. Saleable units go back into stock. Damaged units stay out of stock pending repair or disposal. A confirmed inspection is final.
6. In **Sales orders → Damaged returns**, select **Record outcome** for the correct return and SKU. Enter a unique reference, the number of units, the outcome and a note. Choose **Repaired** only after checking the units are saleable. Choose **Disposed** for units permanently removed. You can split a return across several entries. Each saved entry is permanent. Check **History** on the order for quantities, dates, notes and the employee responsible.

Repairs increase available stock. Disposal closes the selected quantity without subtracting it again. Neither action reopens a shipment or changes customer credits. The original cost remains in cost of sales. Record repair expenses separately.

**Products** shows current balances. **Finished goods** shows production history and batch costs. **Dashboard** shows the value awaiting dispatch and the value shipped after returns, subject to role permissions. Review financial credits separately in **GST invoices**. Keep company files, setup keys and databases out of Git.

## Bill an order and track payment

1. In **Contacts**, set up the seller profile. Add customers and suppliers or complete the entries created from earlier orders. A state entry starts with the two-digit code and a space, for example `29 Karnataka`. The app checks GSTIN format and the state prefix. It cannot verify a registration with a government service.
2. Book the products in **Sales orders** at their prices before GST. Select or type the customer's exact name. Fill in the customer's billing address and state in **Contacts** before issuing the invoice. Include the GSTIN for a registered buyer.
3. In **GST invoices → New invoice**, choose an order. Under **Invoice coverage**, choose the whole order or a specific dispatch. The whole order includes units awaiting dispatch. A dispatch invoice covers only quantities sent on that shipment. Enter the HSN, tax rate and verified cost per unit for each product. Select the place of supply. Check the delivery address and reverse charge setting. The ordinary domestic calculation compares the seller's state code to the place of supply. It splits local tax into CGST and the selected SGST or UTGST, or calculates IGST for a different state. Reverse charge adds no tax to the amount payable to the seller.
4. Check the amounts before recording. The app numbers invoices by financial year starting in April. The first invoice fixes the billing method. A whole-order invoice blocks any further billing. If you select a dispatch, invoice each remaining shipment separately. Each dispatch can be invoiced once. Older orders with returns that have no dispatch reference use whole-order billing. Issuing locks the invoice details and blocks cancellation of the sale. Contact edits leave the issued details intact. Dispatch is a separate stock action.
5. Open the invoice number to review payments and print or save a PDF. Use **Record payment** for money already received. Enter a unique reference for each full or partial payment. Overpayments are blocked. The app records the payment on the current business date.
6. To correct a payment entry, open the invoice number, select **Reverse payment** and enter the reason. A full reversal reopens the balance and reduces net collections on the correction date. The original receipt stays in history. Enter the replacement with a new reference. Payment reversals are locked once a refund has been recorded against the invoice.

## Credit a customer return

1. An owner, administrator or accountant can open **GST invoices → Review credit** once the returned units have a matching invoice and any required inspection is complete. A return received before billing appears for review when the invoice is issued.
2. Compare quantities, the original prices, tax split and proposed balance. Choose **Issue credit note** once per return. The invoice stays intact. The credit reduces the balance and appears in invoice history for printing. Tax rounding across partial credits reconciles to the original line total when the entire line comes back.
3. If the customer has paid more than the adjusted invoice, the difference appears as **Refund due**. Use **Record refund** only after paying the customer separately. Enter the reference and the amount paid. The app rejects refunds larger than the current amount owed.

In **GST invoices → Monthly GST sales register**, choose the month and select **Export GST CSV**. Each row represents a product on an invoice or a credit note issued during that month. Credits show negative quantities and amounts and link back to the original invoice. Handle this file as confidential customer data.

Check your tax treatment and document requirements with your accountant before live use. The app does not classify goods, determine the correct rate, validate registration status, generate an IRN, file returns or transfer money. Issued invoices cannot be edited.

## Attendance, pay and monthly results

- **Attendance & pay** uses employee accounts in the selected company. Mark each working date. Present and paid leave count as one day, half days count as 0.5 and unmarked or absent days contribute zero. You can change a date before finalising. Review omissions and select a completed month to finalise. Gross pay is daily pay times paid days plus bonus. Enter a fixed deduction, a percentage of gross pay or both. The rate includes the bonus in its base. The app rounds the percentage amount to the nearest paise and adds the fixed deduction. Review the preview and avoid entering the same deduction twice. Finalising locks attendance and pay for that employee and month. Record payment only after paying the employee separately.
- **Profit & loss** shows the selected month's invoiced revenue before GST, less the unit costs entered when invoicing, operating expenses and gross payroll. Mark payroll already included in product costs to avoid counting those wages twice. Enter other expenses once. Credit notes reduce revenue in the month of issue. Only restocked items reverse the associated product cost. Net collections use payment, reversal and refund dates and appear separately. Unbilled shipments and pending payroll are excluded. This is a management report based on entered values. It does not perform statutory payroll calculations, bank reconciliation or a full ledger close.
- **Ask AI** checks workspace records and suggests next steps. See [examples and limits](#ask-ai).

## Back up and recover

The owner can use **Backups → Back up now** before major changes or at the end of a shift. The full app also checks on startup, hourly while running and at clean shutdown for a daily snapshot after owner registration. An existing daily copy is kept unchanged. Records entered after that copy require a later snapshot. No automatic copies are created while the app is closed.

Each new snapshot is an AES-256-GCM encrypted file (`.eos`) with a matching SHA-256 checksum in `.runtime/backups`. Keep both files together with their original names. Snapshots include active business tables across all companies and account password hashes. The app excludes sessions, pending activation codes, owner recovery codes, the backup key and obsolete pre-migration tables. Backups remain until you remove them.

The working database contains the backup key, so protect the database as well as the app folder. The live database, temporary files during creation, restored copies, exported CSVs and previous v0.6 SQLite snapshots are **unencrypted**. Review cloud sync settings if your folder is inside OneDrive. Keep a protected copy off the device and check the available disk space. Restore only trusted snapshots.

To check an existing encrypted file, choose **Backups → Verify snapshot** as the owner. EnterpriseOS checks the checksum, opens the file with this installation’s backup key and checks database integrity, references, schema and owner access. It shows whether the active company was present and its product count at that point. The temporary copy is discarded. No records are restored. This does not test a key you stored separately. Keep both the saved key and a protected off-device copy.

For a separate recovery drill using your saved key, select **Recovery steps**, copy the snapshot name and stop the app. Use the matching version. In a fresh PowerShell window in the project directory, run the following commands. Paste the filename alone at the prompt.

```powershell
$name = Read-Host "Snapshot filename"
.\.venv\Scripts\python.exe -m backend.recovery $name
```

For an encrypted snapshot, type the saved backup key into the hidden prompt. The tool verifies the checksum, decrypts the file, and checks database consistency before writing a separate copy. Legacy v0.6 snapshots use their checksum and database checks. After successful verification, copy the new database path printed by the command. Open that separate database for inspection in the same PowerShell window.

```powershell
$copy = Get-Item -LiteralPath (Read-Host "Full path of the verified recovery copy") -ErrorAction Stop
$env:ENTERPRISEOS_DB = "sqlite:///" + $copy.FullName.Replace("\", "/")
.\.venv\Scripts\python.exe local.py serve --port 8422 --open
```

Sign in using the password in effect at backup time. Check companies, stock, invoices, payments and payroll. Renew pending invitations, generate a fresh owner recovery code and save the new backup key if you adopt this copy. Retain the earlier key for older snapshots. Stop with Ctrl+C and close this PowerShell window to clear the temporary database setting. The regular launcher continues to use the original database. Recovery does not overwrite the original or import records into PostgreSQL.

## Ask AI

Use the floating **Ask AI** button on desktop or mobile. In the installed application, **Ask EnterpriseOS** opens a larger chat. Choose a suggested question or type your own in English. Press Enter to send. Use **Close** or Escape to return to work. The bin icon clears the conversation.

| Try this | What to check |
| --- | --- |
| What should I do first? | A suggested order for reviewing visible alerts, with supporting record IDs. |
| Which items have low stock? | Available units at or below a positive minimum. Zero means alerts are off. |
| WHL-05 | On-hand, reserved and available units for that SKU in Aero Works. |
| Can we build 200 chairs? | In the demo, compare current capacity, missing parts and quantities on order. Follow with “What about 175?” |
| SO-1024 | Sample order status and quantities awaiting dispatch. |
| How do I upload products? | Catalogue instructions for owners and administrators. |
| Which invoices are unpaid? | Outstanding customer balances in the installed app for finance roles. |

Use the **Source** button under a response to inspect the corresponding screen. A reply reflects the records at the time of the question. Ask again after a change. The report month applies only to profit and payroll. For production, use a full model name if there are multiple designs. Each revision uses the same available parts.

The assistant cannot alter stock, approve invoices, pay staff or contact anyone. Its suggestions are prompts to review records. It cannot answer arbitrary external questions or guarantee future outcomes. A missing, ambiguous or unsupported query should prompt clarification. Check the matched record, period and permissions before relying on an answer.

You can ask two separate questions in one message, for example “Which items have low stock? And which deliveries are overdue?” Check each source separately. On a compatible browser, choose **Download on-device AI** to enable optional language matching. The download can be several gigabytes. The model uses your typed question and a list of permitted topics to suggest up to two questions for you to confirm. The model receives no separate company records. Answers come from fixed calculations and workflow instructions. The full app refreshes the signed-in workspace and sends only predefined report questions and the period to its authenticated reporting endpoint. The demo uses sample data in this tab. Conversations stay in memory and clear when you switch roles or companies, reload, sign out or clear the chat. Do not paste credentials into chat.

## Access and companies

Choose **Use my assigned role** at sign-in, or select the role assigned by your employer. The server checks credentials and membership. Selecting a different title cannot elevate access.

| Role | What the person can do |
| --- | --- |
| Owner | Run all workflows, manage companies and staff, and create backups of all companies |
| Administrator | Manage operations, contacts, billing, payroll, financial reports and non-admin employees |
| Accountant | Inspect orders, manage contacts, billing, customer credits, payments, refunds and payroll, view profit and loss, post and reverse purchase entries |
| Warehouse manager | Receive goods, complete reserved jobs, dispatch sales, receive customer returns and check quantities without prices |
| Salesperson | View finished products and sale prices, book orders, view own orders and cancel own unshipped, uninvoiced bookings |
| Factory manager | Plan, reserve, complete and cancel builds, receive and return materials, dispatch orders, receive customer returns and view quantities without prices |
| Product engineer | Manage bill of materials revisions, plan builds, reserve components and cancel reservations |

The server checks permissions and company membership for each request. Each company has its own orders, stock, designs, employees, journal and activity history. The owner can switch between companies. Usernames are unique across the installation.

In **Employees**, the owner or an authorised administrator can create a single-use activation code. It expires after 24 hours. No email is sent. For a test account, sign out and choose **I have an activation code** on the same installation. A new code invalidates the previous one. Saving a role or disabling access revokes the affected sessions. The activity panel shows the latest 100 recorded events for that company.

In **Employees → Review role permissions**, choose a role to see its server permissions and open session count. **Refresh access** reloads the team. **End sessions** signs the selected employee out of this company without disabling their account. They can sign back in. Administrators cannot end owner or administrator sessions. A stale access form asks you to refresh if someone else changed the employee's role or status.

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

**Expected by** adds an estimated delay to the promised date. Each supplier has a separate history of up to 30 recent eligible deliveries. After five deliveries, the app starts checking the median delay against each subsequent order. The planning buffer requires at least five checks. The estimated dates must have a lower mean absolute error than the promised dates both overall and in the latest ten checks (or all available checks if fewer). A recent tie or loss stops the extra allowance, even when older orders still favour the estimate. Checks are ordered by order date, then order ID for same-day orders. No date is shown for overdue or completed orders, or when evidence is insufficient. Actual lead times can still change.

### Check your delivery history

Owners and administrators can open **Suppliers → Check delivery history → Check company orders**. The review uses the active company’s saved purchases and the same eligibility rules as live estimates. It counts open or partial orders, missing dates and inconsistent or future dates separately. Each completed purchase counts once, even if it arrived in several shipments. A new company can run the check with no orders.

The result shows the order date range, how often the estimate was closer, tied or worse, and how recent performance compares with the full history. **Download summary** saves all suppliers, including those outside the current search, in a JSON file labelled by source and check date. It includes supplier names and, for saved purchases, the company name. It omits individual order IDs and costs. Keep this file private.

Choose **Try 60 example orders** to see a fictional comparison, or download the [blank CSV template](../web/public/enterpriseos-delivery-history.csv). Enter one completed purchase per row for a single company. Use a UTF-8 CSV with up to 5,000 orders and 500 KB.

| Column | What to enter |
| --- | --- |
| order_id | Unique order reference, up to 80 characters |
| supplier | Consistent supplier name, up to 80 characters |
| ordered_on | Order date |
| promised_on | Original date promised by the supplier |
| delivered_on | Date the last item arrived |
| recorded_on | Date the final receipt was entered into your records |

Use YYYY-MM-DD for all four dates. Include both early and late deliveries. Exclude outstanding orders. A delayed entry becomes usable only for orders opened **after** its recording date. Early arrivals count towards date error even though they contribute zero days of delay to the planning buffer.

The report compares average absolute date errors with and without an extra allowance. Smaller is better. If you see **More history needed**, the supplier has fewer than five usable historical checks. If the estimates fail to improve on the promise or the recent buffer is zero, keep the promised date. The separate risk comparison tests how well the model predicts whether an order will be late.

The local server processes the file in memory and returns summary results. Closing the dialog clears the results. The check never imports orders or affects live estimates, inventory or accounts. Use **Purchase orders** and actual receipt dates for ongoing tracking.

## Explore the older offline sample

Double-click **EnterpriseOS-Preview.html** in the extracted folder to explore a self-contained demo in your browser. You can try receiving 50 casters on PO-1041 and check the change in **Build planner**. The preview uses sample data in memory. Reloading restores the examples. It has no sign-in, database connection or external resources.

## Project guidelines

Keep actual business records, exports, backups, recovery keys and credentials out of Git. Report problems with fictional data. GitHub access and EnterpriseOS employee accounts are independent.

Use white and light grey surfaces, fine dividers, readable typography and restrained blue accents. Pair subtle status colours with descriptive labels. Check changes in the order table, production planner and role-specific views.

## Development

Use Python 3.13 and Node.js 22 on Windows x64. The automated test suite runs on Linux. Open **EnterpriseOS.code-workspace** in VS Code. Choose **Terminal → Run Task** to start the app, rebuild the interface or run tests. The [standalone lesson](lesson-01.md) only needs Python.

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

- **Local PostgreSQL 17** is optional on Windows x64. For a new checkout, run the command below before first launch to install the local binaries. The launcher creates a cluster under `.runtime` on loopback port 55438 and uses a separate application role. Stop the app before stopping the database with `.venv\Scripts\python.exe local.py stop-db`.
- **SQLite** is the fallback on a new checkout. Run `.venv\Scripts\python.exe local.py serve --open --sqlite` to select it explicitly. Records live in `data/enterpriseos.db`.
- **External PostgreSQL** uses `ENTERPRISEOS_DB` with a SQLAlchemy postgresql+psycopg URL. Use a dedicated development database with schema creation privileges. Sample data requires an explicit `ENTERPRISEOS_DEMO=1` on this database.

```powershell
npm.cmd install --prefix .runtime --ignore-scripts --no-fund --no-audit @embedded-postgres/windows-x64@17.12.0-beta.19
```

Keep local databases, runtime files and credentials out of Git. Switching databases does not transfer data. Back up local data before upgrading. At startup, migration 2 copies the original business records into the first company and retains the original tables as an upgrade snapshot. Subsequent writes use the company-specific tables. Migration 3 adds delivery dates, production orders, component commitments and receipt lot issues. It leaves existing receipt quantities intact. Migration 4 adds production costs, supplier returns and credits. Migration 5 adds roles, products, opening balances and sales orders. Existing component SKUs are carried forward. Migration 6 adds contacts, billing, payments, attendance, payroll and expenses. Migration 7 adds owner recovery and a per-database backup key. Migration 8 adds count history and lot tracking. Migration 9 adds payment reversals and pay deduction rates. Migration 10 adds sales lines, shipment and return history, customer credits and refunds. Older orders become single-line orders. Each previously dispatched order gets one historical shipment. Existing invoice details remain intact. Migration 11 links invoices and customer returns to dispatches and records inspection decisions. Prior invoices retain whole-order coverage and historical returns keep their stock effect. Migration 12 adds a repair and disposal register. Earlier damaged returns await action until an employee records what happened to them.

### Checks

After editing the chat modules in `web/app`, run `python -m tests.sync_assistant` to embed them in the offline demo. Run `node --test tests/agent.test.mjs` for the question, calculation and permission checks. Browser tests check that the embedded version matches the modules.

```powershell
.venv\Scripts\python.exe local.py test
.venv\Scripts\python.exe local.py test --sqlite
npm.cmd --prefix web run check
```

Tests cover three-way matching, partial and concurrent deliveries, immutable revisions, migration, owner registration, access control, company isolation, session revocation, offline docs, journal reversals, tax calculations, competing payments, payroll locks, assistant permissions and snapshot recovery. Sales checks cover partial shipments, competing dispatches, returns, credits, tax rounding and refunds. An encrypted v0.7 backup test checks order history, stock and invoice preservation. Upgrade checks open a fictional v0.6 backup and verify that the original file and historical net pay stay unchanged. Local PostgreSQL tests use temporary schemas. Tests use SQLite on a machine without local PostgreSQL unless `ENTERPRISEOS_TEST_POSTGRES` points to a dedicated test database.

The read-only GitHub Actions workflow runs on relevant pushes to `develop`. It checks SQLite, a temporary PostgreSQL cluster, TypeScript, the production build and Chrome workflows using fictional data. It does not deploy the app.

## Operating limits and acceptance checks

The Windows launcher is designed for one private computer. Different employees sign in on the same installation. A separate checkout has a separate database. Back up the original database before an upgrade. Validate against a copy of your records before relying on the system. The older HTML demonstration is independent and resets on refresh.

The app supports whole-unit quantities, up to 20 products per sales order, whole-order or per-dispatch invoicing, one final supplier invoice per purchase, and a two-account purchase journal. The planner checks material availability. Dispatch and billing are independent. Reconcile open orders, recorded costs, tax and payments before relying on monthly totals.

1. Run **Check company orders** on representative company records and review recent accuracy before using the suggested allowances in purchasing.
2. Review the permissions of each employee before handing over a login. Use **Employees → End sessions** when access should end immediately.
3. Run a recovery drill with your separately saved key before depending on the first backup. Verify a few representative stock, sales and billing records in the separate copy.

The public demo runs entirely in the browser with sample data. The [hosted pilot](hosting.md) supports employee access across devices. Government tax filing and payment processing are outside the scope of this release. Keep the local API on loopback.
