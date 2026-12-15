import { useState, useEffect } from "react";
import { api, money, day, type Order } from "./data";

type Entry = {
  invoice: string;
  order_id: string;
  kind: "post" | "reverse" | "credit" | "credit_reversal";
  credit_id?: string;
  return_id?: string;
  login: string;
  amount: number;
  stamp: string;
  debit: string;
  credit: string;
  note: string;
  supplier: string;
};
type LedgerData = { entries: Entry[]; net: number; turnover: number };
export function Ledger({ orders }: { orders: Order[] }) {
  const [ledger, set] = useState<LedgerData>(),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  const [selected, select] = useState<Order>(),
    [reason, setReason] = useState("");
  const load = () =>
    api<LedgerData>("ledger")
      .then(set)
      .catch((e) => fail(e.message));
  useEffect(() => {
    void load();
  }, [orders]);
  if (!ledger) return <p>{error || "Loading journal…"}</p>;
  const { net, entries, turnover } = ledger;
  const recorded = new Set(entries.map((e) => e.invoice));
  const reversed = new Set(
    entries.filter((e) => e.kind === "reverse").map((e) => e.invoice),
  );
  const undone = new Set(
    entries.filter((e) => e.kind === "credit_reversal").map((e) => e.credit_id),
  );
  const credited = new Set(
    entries
      .filter((e) => e.kind === "credit" && !undone.has(e.credit_id))
      .map((e) => e.invoice),
  );
  const eligible = orders.filter(
    (o) => o.status === "Approved" && !recorded.has(o.invoice!),
  );
  const reverse = selected && recorded.has(selected.invoice!);
  async function commit() {
    if (!selected || busy) return;
    wait(true);
    fail("");
    try {
      await api(
        "orders/" + selected.id + (reverse ? "/reverse" : "/post"),
        reverse ? { reason } : {},
      );
      select(undefined);
      setReason("");
      await load();
    } catch (e) {
      fail(e instanceof Error ? e.message : "Entry could not be saved.");
    } finally {
      wait(false);
    }
  }
  function choose(o?: Order) {
    setReason("");
    fail("");
    select(o);
  }
  return (
    <div className="stack">
      <section className="stats finance">
        <article>
          <span>Net purchases · Debit</span>
          <b>{money(net)}</b>
          <small>1200 · Purchase journal</small>
        </article>
        <article>
          <span>Accounts payable · Credit</span>
          <b>{money(net)}</b>
          <small>2100 · Purchase journal</small>
        </article>
        <article>
          <span>Awaiting posting</span>
          <b>{eligible.length}</b>
          <small>Approved invoices</small>
        </article>
      </section>
      {error && <p role="alert">{error}</p>}
      {selected && (
        <section className="panel padded stack" aria-label="Confirm journal">
          <h2>
            {reverse ? "Reverse entry" : "Post purchase"} · {selected.invoice}
          </h2>
          <p>
            {selected.supplier} · {selected.id}{" "}
            {selected.returned_value > 0 && (
              <small>
                Returned goods · {money(selected.returned_value)}. Supplier
                credits are posted separately.
              </small>
            )}
          </p>
          <div className="ledger">
            <div>
              Debit · {reverse ? "Accounts payable" : "Inventory"}
              <b>{money(selected.billed_value)}</b>
            </div>
            <div>
              Credit · {reverse ? "Inventory" : "Accounts payable"}
              <b>{money(selected.billed_value)}</b>
            </div>
          </div>
          {reverse && (
            <label>
              Reason for reversal
              <input
                required
                maxLength={80}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
              <small>
                The original entry stays in the journal. Reposting is
                unavailable in this version.
              </small>
            </label>
          )}
          <div className="actions">
            <button disabled={busy} onClick={() => choose()}>
              Cancel
            </button>
            <button
              className="primary"
              disabled={busy || (!!reverse && !reason.trim())}
              onClick={commit}
            >
              {reverse ? "Confirm reversal" : "Confirm posting"}
            </button>
          </div>
        </section>
      )}
      <section className="panel">
        <h2 className="padded">Approved invoices</h2>
        {eligible.length ? (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Invoice</th>
                  <th>Supplier</th>
                  <th>Amount</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {eligible.map((o) => (
                  <tr key={o.id}>
                    <td>
                      {o.invoice}
                      <small>{o.id}</small>
                    </td>
                    <td>{o.supplier}</td>
                    <td>{money(o.billed_value)}</td>
                    <td>
                      <button disabled={busy} onClick={() => choose(o)}>
                        Review posting
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="padded">No approved invoices awaiting posting.</p>
        )}
      </section>
      <section className="panel">
        <h2 className="padded">Journal entries</h2>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Invoice</th>
                <th>Account</th>
                <th>Debit</th>
                <th>Credit</th>
                <th>Recorded by</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((e) => (
                <tr key={JSON.stringify([e.invoice, e.kind, e.credit_id])}>
                  <td>
                    {e.credit_id || e.invoice}
                    {e.credit_id && (
                      <small>
                        {e.invoice} · {e.return_id}
                      </small>
                    )}
                    <small>
                      {
                        {
                          post: "Purchase",
                          reverse: "Reversal",
                          credit: "Supplier credit",
                          credit_reversal: "Credit reversal",
                        }[e.kind]
                      }{" "}
                      · {day(e.stamp)}
                    </small>
                    {e.note && <small>{e.note}</small>}
                  </td>
                  <td>
                    {e.debit}
                    <br />
                    {e.credit}
                  </td>
                  <td>
                    {money(e.amount)}
                    <br />—
                  </td>
                  <td>
                    —<br />
                    {money(e.amount)}
                  </td>
                  <td>{e.login}</td>
                  <td>
                    {e.kind === "post" &&
                      (credited.has(e.invoice) ? (
                        <small>Reverse credits first</small>
                      ) : reversed.has(e.invoice) ? (
                        "Reversed"
                      ) : (
                        <button
                          disabled={busy}
                          onClick={() =>
                            choose(orders.find((o) => o.id === e.order_id))
                          }
                        >
                          Reverse
                        </button>
                      ))}
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <th colSpan={2}>Total activity</th>
                <th>{money(turnover)}</th>
                <th>{money(turnover)}</th>
                <th colSpan={2}>Balanced</th>
              </tr>
            </tfoot>
          </table>
        </div>
      </section>
      <small>
        Local inventory purchases only. Posting affects these two accounts. No
        payment is sent.
      </small>
    </div>
  );
}
