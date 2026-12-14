"""Run a fresh example each time. All records are fictional."""
import argparse
from contextlib import closing
from purchasing import connect, create_order, receive, record_invoice, match_invoice


def money(paise):
    rupees, remainder = divmod(abs(paise), 100)
    sign = "-" if paise < 0 else ""
    return f"{sign}INR {rupees:,}.{remainder:02d}"


def demo(delivered):
    with closing(connect()) as db:
        # Step 1. Agree to buy 1,000 chair wheels at INR 500 each.
        create_order(db, "PO-101", "Demo Parts", "WHEEL-01", 1000, 50_000)
        # Step 2. Only a receipt increases the received quantity.
        if delivered:
            receive(db, "GRN-1", "PO-101", delivered)
        # Step 3. Compare the supplier's bill with the order and all receipts.
        record_invoice(db, "INV-81", "PO-101", 1000, 50_000)
        result = match_invoice(db, "INV-81")
        print("EnterpriseOS  /  Purchasing  /  PO-101  /  Chair wheels")
        print(f"Ordered {result.ordered}   Received {result.delivered}   Billed {result.billed}")
        print("Invoice total             ", money(result.invoice_paise))
        print("Received at agreed price  ", money(result.received_value_paise))
        print("Invoice minus receipts    ", money(result.difference_paise))
        print("Decision                  ", result.status)
        for issue in result.issues:
            print(" -", issue)
        print("Simulation only. No payment or journal entry was made.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--received", type=int, default=950, help="Delivered units, 0 to 1000")
    args = parser.parse_args()
    if not 0 <= args.received <= 1000:
        parser.error("Received quantity must be between 0 and 1000.")
    demo(args.received)
