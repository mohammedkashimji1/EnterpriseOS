import { useState } from "react";
import { Download, FileChartColumn } from "lucide-react";
import { api, num, type SupplyReport } from "./data";
import { Dialog } from "./dialog";

type Forecast = NonNullable<SupplyReport["suppliers"][number]["forecast"]>;
type Evaluation = {
  orders: number;
  risk: SupplyReport["model"];
  suppliers: (Forecast & { supplier: string })[];
};

function exampleHistory() {
  const date = (days: number) => new Date(Date.UTC(2024, 0, 1 + days)).toISOString().slice(0, 10);
  const rows = ["order_id,supplier,ordered_on,promised_on,delivered_on,recorded_on"];
  for (let i = 0; i < 60; i++) {
    const start = i * 6;
    const due = start + 4;
    const supplier = i % 2 ? "Sample Metals" : "Sample Packaging";
    const received = due + (i % 2 ? (i % 5 === 0 ? 1 : 3) : (i % 6 === 0 ? -1 : 0));
    rows.push(["PO-" + i, supplier, date(start), date(due), date(received), date(received + 1)].join(","));
  }
  return rows.join("\n");
}

function days(value: number) {
  return value + (value === 1 ? " day" : " days");
}

function Results({ data, sample }: { data: Evaluation; sample: boolean }) {
  const { orders, suppliers, risk } = data;
  const [query, search] = useState("");
  const filtered = suppliers.filter(s => s.supplier.toLowerCase().includes(query.trim().toLowerCase()));
  return <section className="history-results" aria-label="Delivery check results">
    <h3>{sample ? "Example results" : "File results"}</h3>
    <p>{num(orders)} completed {orders === 1 ? "order" : "orders"} · {num(suppliers.length)} {suppliers.length === 1 ? "supplier" : "suppliers"}</p>
    <small>Average distance from the actual delivery date, including early arrivals. Lower is better.</small>
    {suppliers.length > 5 && <label>Find supplier
      <input type="search" value={query} onChange={e => search(e.target.value)} />
    </label>}
    {filtered.slice(0, 30).map(s =>
      <article className="history-result" key={s.supplier}>
        <div className="split"><strong>{s.supplier}</strong>
          <span>{s.buffer ? "Allow " + days(s.buffer) + " extra" :
            s.checks < 5 ? "More history needed" : "Use promised date"}</span>
        </div>
        <small>{num(s.checks)} historical {s.checks === 1 ? "check" : "checks"} · {s.samples} recent {s.samples === 1 ? "delivery" : "deliveries"}</small>
        {s.error_days !== null && s.promised_error !== null && <div className="history-errors">
          <div><small>With estimate</small><strong>{days(s.error_days)}</strong></div>
          <div><small>Promised date</small><strong>{days(s.promised_error)}</strong></div>
        </div>}
      </article>
    )}
    {!filtered.length && <small>No matching suppliers.</small>}
    {filtered.length > 30 && <small>Showing the first 30 matches. Narrow your search to see others.</small>}
    <p>Each check uses at least five earlier deliveries recorded before the order date.
      We suggest extra days only after five or more checks show a smaller average error.</p>
    <details>
      <summary>Late delivery risk · {risk.enabled ? "Improved on the baseline" : "No recommendation"}</summary>
      <p>{num(risk.tested)} historical checks against the overall late rate.
        {risk.brier !== null && risk.baseline !== null &&
          " Brier score " + risk.brier.toFixed(3) + " vs " + risk.baseline.toFixed(3) + " for the baseline. Lower is better."}
        {" "}Risk scoring requires at least 20 deliveries with both late and on-time outcomes and five checks that collectively beat the baseline.</p>
    </details>
  </section>;
}

export function DeliveryHistory({ company }: { company: string }) {
  const [open, show] = useState(false);
  const [busy, wait] = useState(false);
  const [error, fail] = useState("");
  const [result, save] = useState<{ data: Evaluation; sample: boolean }>();
  async function check(file?: File) {
    if (busy) return;
    wait(true);
    fail("");
    save(undefined);
    try {
      if (file && (!file.size || file.size > 500_000)) throw new Error("Choose a nonempty CSV of up to 500 KB.");
      let content = "";
      if (file) {
        try {
          content = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
        } catch {
          throw new Error("Could not read this file. Save it as UTF-8 CSV.");
        }
      } else content = exampleHistory();
      const data = await api<Evaluation>("suppliers/evaluate", { company, content });
      save({ data, sample: !file });
    } catch (err) {
      fail(err instanceof Error ? err.message : "Unable to check delivery history.");
    } finally {
      wait(false);
    }
  }
  function close() {
    if (busy) return;
    show(false);
    save(undefined);
    fail("");
  }
  return <>
    <button onClick={() => show(true)}><FileChartColumn /> Check delivery history</button>
    {open && <Dialog title="Check delivery history" close={close}>
      <div className="history-check">
        <p>Test estimated dates against completed orders. This check runs separately from your company records. It saves no orders and leaves live estimates unchanged.</p>
        <a href="/enterpriseos-delivery-history.csv" download="enterpriseos-delivery-history.csv">
          <Download /> Download delivery CSV template
        </a>
        <small>One row per completed order. Use YYYY-MM-DD for all dates. Enter the final delivery date and the date it was recorded. Up to 5,000 orders or 500 KB.</small>
        <label>Delivery history CSV
          <input type="file" accept=".csv,text/csv" disabled={busy} onChange={e => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file) void check(file);
          }} />
        </label>
        <button disabled={busy} onClick={() => void check()}>Try 60 example orders</button>
        {busy && <p role="status">Checking dates…</p>}
        {error && <p role="alert">{error}</p>}
        {result && <Results {...result} />}
      </div>
    </Dialog>}
  </>;
}
