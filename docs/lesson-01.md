# EnterpriseOS | Lesson 1

Build a system for a fictional office chair manufacturer. Start with a question the purchasing, warehouse and finance teams can all check. Did we receive what the supplier billed us for?

## Run it in VS Code

Extract the ZIP. In VS Code choose File > Open Folder and select the folder containing demo.py. Open Terminal > New Terminal. Use Python 3.10 or newer. This lesson uses only the standard library.

```powershell
python demo.py
python demo.py --received 1000
python -m unittest -v
```

On Windows, try py instead of python if needed. Alternatively, choose Terminal > Run Task and select any of the three EnterpriseOS tasks if python is on your PATH.

## Follow a purchase through the company

1. Purchasing orders 1,000 wheels at ₹500 each. The purchase order records the agreement.
2. A warehouse worker counts 950 wheels. The goods received note (GRN) records the delivery.
3. Finance receives an invoice for 1,000 wheels. The program compares it against the order and the GRN. This is called three-way matching.
4. The invoice exceeds the received value by 50 × ₹500 = ₹25,000. The program holds the invoice for investigation. The rest of the shipment could be in transit.
5. Run the second command to simulate a complete delivery. The invoice is ready for a person to review.

Each command starts a fresh in-memory SQLite database. The test named test_short_delivery_then_completion demonstrates two deliveries against the same order in a single database. No real payments, journal entries or external requests occur.

## Read the code in this order

1. In demo.py, follow demo() from top to bottom. Note that 50_000 paise means ₹500. Money uses integers so arithmetic stays exact.
2. In purchasing.py, inspect the tables in connect(). A single order can have several receipts. Follow the order ID to see how the tables connect.
3. Read match_invoice(). Look for three separate comparisons. If the invoice says 500 wheels at ₹1,000, its total is still ₹5,00,000. It should fail both the quantity and price checks.
4. In test_purchasing.py, find the test for equal totals. Run the tests after each change.

## Your first exercise

Predict the result before running `python demo.py --received 980`. How many wheels are missing? What amount should the reviewer investigate? Check your prediction against the output.

Then add this method inside PurchasingTests, at the same indentation as the other test methods.

```python
    def test_twenty_missing(self):
        receive(self.db, "R1", "PO", 980)
        result = self.invoice()
        self.assertEqual(result.difference_paise, 1_000_000)
        self.assertEqual(result.status, "HOLD")
```

Run `python -m unittest -v` again. Expect nine passing tests. Explain why 1,000,000 paise equals ₹10,000.

## Scope of the exercise

One fictional company, one item per order, one final invoice per order, multiple receipts, whole units, INR, no taxes or freight. The strict matching rule holds partial invoices. In a later version, legitimate partial billing will need explicit allocation of invoice quantities to receipts. Received quantity does not track consumption or returns. Use sample data only.

## Build plan

Keep one Python application with separate modules and a shared database while learning. Add a Next.js web interface after the data flow works. Use one small milestone per branch, with example data and tests for every business rule.

| Milestone | What to build | How we know it works |
| --- | --- | --- |
| 1. Three-way match | This Python lesson | Short delivery is held and the second receipt resolves it |
| 2. Purchasing API | FastAPI, PostgreSQL, migrations, products, suppliers, order lines and receipts | Restart the server and retrieve an order with both receipts. Retrying a receipt cannot double the stock |
| 3. Web workspace | Next.js, roles for purchasing, warehouse and finance, review history | A warehouse user can receive goods but cannot approve invoices. The server enforces this |
| 4. Product engineering | Versioned bill of materials and production orders | 200 chairs using 5 wheels each require 1,000 wheels. With 950 in stock, show a shortage of 50 and preserve the original design revision |
| 5. Logistics | Shipments, expected arrival dates, freight, dispatch and returns | Trace a late 50-wheel delivery to the 10 chairs waiting on it |
| 6. Accounting | Reviewed postings, balanced journal entries, reversals and cost reports | A repeated approval cannot post twice. Every journal balances. Have an accountant review the rules before real use |
| 7. Machine learning | Predict supplier delays at order time | Log promised dates and actual arrival dates. Compare a model against a historical late-rate baseline on later orders. Exclude information recorded after prediction time |
| 8. Pilot readiness | Company isolation, permissions, audit logs, CI, backups and recovery | Test cross-company access denial and restore a backup in a separate environment |

For the first ML experiment, use synthetic data to exercise the pipeline. Report real-world performance only after testing on appropriate historical deliveries. Keep exact quantity, price and accounting checks deterministic.
