import { useEffect, useRef, useState } from "react";
import { ChevronDown, Download, FileChartColumn } from "lucide-react";
import { api, day, num, type SupplyReport } from "./data";
import { Dialog } from "./dialog";

type Forecast = NonNullable<SupplyReport["suppliers"][number]["forecast"]>;
type Source = "company" | "file" | "example";
type Evaluation = {
  as_of: string;
  first_order: string | null;
  last_order: string | null;
  excluded: { open: number; missing_dates: number; invalid_dates: number } | null;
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

type Review = { source: Source; data: Evaluation };

function downloadSummary({ data, source }: Review, companyName: string) {
  const report = { source, company: source === "company" ? companyName : undefined, ...data };
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "delivery-review-" + source + "-" + data.as_of + ".json";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function Comparison({ supplier: s }: { supplier: Evaluation["suppliers"][number] }) {
  return <article className="history-result">
    <div className="split">
      <strong>{s.supplier}</strong>
      <span>{s.buffer ? "Allow " + days(s.buffer) + " extra" :
        s.reason === "insufficient" ? "More history needed" : "Use promised date"}</span>
    </div>
    <small>{num(s.checks)} historical {s.checks === 1 ? "check" : "checks"} · {s.samples} recent {s.samples === 1 ? "delivery" : "deliveries"}</small>
    {s.error_days !== null && s.promised_error !== null && <>
      <div className="history-errors">
        <div><small>With estimate</small><strong>{days(s.error_days)}</strong></div>
        <div><small>Promised date</small><strong>{days(s.promised_error)}</strong></div>
      </div>
      <small>Closer {num(s.better)} · Tied {num(s.tied)} · Further away {num(s.worse)}</small>
    </>}
    {s.recent_checks < s.checks && s.recent_error_days !== null && s.recent_promised_error !== null &&
      <small>Last {s.recent_checks} checks · {days(s.recent_error_days)} estimated vs {days(s.recent_promised_error)} promised</small>}
    {s.reason === "recent_no_gain" &&
      <p className="history-caution">The estimate helped overall, but no longer improves on the promised date in recent checks.</p>}
    {s.reason === "on_time" && <small>The current median delay is zero days.</small>}
  </article>;
}

function Results({ review, companyName }: { review: Review; companyName: string }) {
  const { data, source } = review;
  const { orders, suppliers, risk, excluded, first_order, last_order } = data;
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus(); }, [review]);
  const [query, search] = useState("");
  const [limit, show] = useState(30);
  const needle = query.trim().toLowerCase();
  const filtered = suppliers.filter(s => s.supplier.toLowerCase().includes(needle));
  const title = source === "company" ? "Company results · " + companyName :
    source === "example" ? "Example results" : "File results";
  return <section className="history-results" aria-label="Delivery check results">
    <div>
      <h3 ref={heading} tabIndex={-1}>{title}</h3>
      <small>Checked {day(data.as_of)}</small>
    </div>
    <div className="history-coverage">
      <strong>{num(orders)} completed {orders === 1 ? "order" : "orders"} · {num(suppliers.length)} {suppliers.length === 1 ? "supplier" : "suppliers"}</strong>
      {first_order && last_order && <small>Ordered {day(first_order)}{first_order !== last_order && " – " + day(last_order)}</small>}
      {excluded && <small>Skipped · {num(excluded.open)} open or partial · {num(excluded.missing_dates)} missing dates · {num(excluded.invalid_dates)} inconsistent or future dates</small>}
    </div>
    {orders === 0 ? <p>No eligible deliveries yet. Record a full receipt with its delivery date in Purchase orders, or check an existing CSV below.</p> : <>
      <small>Average distance from the actual delivery date, including early arrivals. Lower is better.</small>
      {suppliers.length > 5 && <label>Find supplier
        <input type="search" value={query} onChange={e => { search(e.target.value); show(30); }} />
      </label>}
      {filtered.slice(0, limit).map(s => <Comparison key={s.supplier} supplier={s} />)}
      {!filtered.length && <small>No matching suppliers.</small>}
      {filtered.length > limit && <button onClick={() => show(limit + 30)}>Show more suppliers ({num(filtered.length - limit)} left)</button>}
      <small>Each check uses at least five earlier deliveries recorded before the order date.
        Extra days require five or more checks and lower average error both overall and in the latest ten checks (or all if fewer).</small>
      <details>
        <summary><ChevronDown /> Late delivery risk · {risk.enabled ? "Improved on the baseline" : "No recommendation"}</summary>
        <p>{num(risk.tested)} historical checks against the overall late rate.
          {risk.brier !== null && risk.baseline !== null &&
            " Brier score " + risk.brier.toFixed(3) + " vs " + risk.baseline.toFixed(3) + " for the baseline. Lower is better."}
          {" "}Risk scoring requires at least 20 deliveries with both late and on-time outcomes and five checks that collectively beat the baseline.</p>
      </details>
    </>}
    <div>
      <button onClick={() => downloadSummary(review, companyName)}><Download /> Download summary</button>
      <small>JSON includes all supplier names and results. Order IDs and costs are omitted.</small>
    </div>
  </section>;
}

export function DeliveryHistory({ company, companyName }: { company: string; companyName: string }) {
  const [open, show] = useState(false);
  const [busy, wait] = useState(false);
  const [error, fail] = useState("");
  const [result, save] = useState<Review>();
  async function check(input: File | "company" | "example") {
    if (busy) return;
    wait(true);
    fail("");
    save(undefined);
    try {
      if (input === "company") {
        const data = await api<Evaluation>("suppliers/review", { company });
        save({ data, source: "company" });
        return;
      }
      let content: string;
      if (input === "example") content = exampleHistory();
      else {
        if (!input.size || input.size > 500_000) throw new Error("Choose a nonempty CSV of up to 500 KB.");
        try {
          content = new TextDecoder("utf-8", { fatal: true }).decode(await input.arrayBuffer());
        } catch {
          throw new Error("Could not read this file. Save it as UTF-8 CSV.");
        }
      }
      const data = await api<Evaluation>("suppliers/evaluate", { company, content });
      save({ data, source: input === "example" ? "example" : "file" });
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
        <p>Compare delivery estimates with actual arrivals for <strong>{companyName}</strong>. Checking history leaves orders, inventory and accounts unchanged.</p>
        <button className="primary" disabled={busy} onClick={() => void check("company")}>Check company orders</button>
        {busy && <p role="status">Checking dates…</p>}
        {error && <p role="alert">{error}</p>}
        {result && <Results review={result} companyName={companyName} />}
        <h3 className="history-other">Check a separate file</h3>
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
        <button disabled={busy} onClick={() => void check("example")}>Try 60 example orders</button>
        <small>Files and examples are evaluated separately. Their orders are never added to your company.</small>
      </div>
    </Dialog>}
  </>;
}
