"use client";

import { useState, type FormEvent } from "react";
import {
  ArrowRight,
  Check,
  ChevronDown,
  ClipboardCheck,
  Package,
  Truck,
} from "lucide-react";
import {
  api,
  day,
  num,
  orderKey,
  type Job,
  type SupplyReport,
  type Workspace,
} from "./data";

import { DeliveryHistory } from "./delivery-history";

export type Selection = { model: string; revision: string; quantity: number };
type Change = "complete" | "cancel" | "reverse";
const actions = {
  complete: [
    "Complete build",
    "Deduct the reserved parts and record the finished units.",
  ],
  cancel: ["Cancel order", "Return this reservation to available stock."],
  reverse: [
    "Reverse completion",
    "Restore the original receipt lots and remove the finished units. Only reverse a recording error.",
  ],
};

export function Production({
  data,
  selection,
  reload,
}: {
  data: Workspace;
  selection?: Selection;
  reload: () => Promise<void>;
}) {
  const can = (permission: string) =>
    data.user.permissions.includes(permission);
  const { jobs, stock, designs } = data;
  const [choice, choose] = useState(
    Math.max(
      0,
      designs.findIndex(
        (d) =>
          d.model === selection?.model && d.revision === selection?.revision,
      ),
    ),
  );
  const [quantity, setQuantity] = useState(String(selection?.quantity ?? 10));
  const [jobId, setId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, note] = useState("");
  const [pending, select] = useState<{ job: Job; action: Change }>();
  const [filter, setFilter] = useState("All");
  const design = designs[choice];
  const n = Number(quantity);
  const valid = Number.isInteger(n) && n >= 1 && n <= 1000000;
  const parts = (design?.parts ?? []).map((p) => {
    const item = stock.find((s) => s.sku === p.sku);
    return {
      ...p,
      name: item?.name,
      available: item?.available ?? 0,
      need: valid ? n * p.units : 0,
    };
  });
  const capacity = parts.length
    ? Math.min(...parts.map((p) => Math.floor(p.available / p.units)))
    : 0;
  const reserved = jobs.filter((j) => j.state === "Reserved");
  const completed = jobs.filter((j) => j.state === "Completed");
  const visible = jobs.filter((j) => filter === "All" || j.state === filter);
  const total = (list: Job[]) => num(list.reduce((a, j) => a + j.quantity, 0));
  async function send(path: string, body: unknown, text: string) {
    if (busy) return;
    setBusy(true);
    setError("");
    note("");
    try {
      await api(path, body);
      select(undefined);
      setId("");
      setFilter("All");
      note(text);
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to update production.");
    } finally {
      setBusy(false);
    }
  }
  function reserve(e: FormEvent) {
    e.preventDefault();
    if (!design || !valid || n > capacity) return;
    const id = orderKey(jobId);
    void send(
      "production",
      { id, model: design.model, revision: design.revision, quantity: n },
      id + " · Parts reserved",
    );
  }
  function apply(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!pending) return;
    const { action, job } = pending;
    const reason = String(
      new FormData(e.currentTarget).get("reason") ?? "",
    ).trim();
    void send(
      "production/" + job.id + "/" + action,
      action === "complete" ? {} : { reason },
      job.id +
        " · " +
        {
          complete: "Build completed",
          cancel: "Reservation released",
          reverse: "Completion reversed",
        }[action],
    );
  }
  function prompt(job: Job, action: Change) {
    setError("");
    note("");
    select({ job, action });
  }
  return (
    <div className="operations">
      <section className="stats finance">
        <article>
          <span>
            <ClipboardCheck />
            Reserved orders
          </span>
          <b>{reserved.length}</b>
          <small>{total(reserved)} units planned</small>
        </article>
        <article>
          <span>
            <Package />
            Finished units
          </span>
          <b>{total(completed)}</b>
          <small>{completed.length} completed orders</small>
        </article>
        <article>
          <span>
            <Check />
            Components allocated
          </span>
          <b>{num(stock.reduce((a, p) => a + p.reserved, 0))}</b>
          <small>Still physically on hand</small>
        </article>
      </section>
      {can("design") &&
        (design ? (
          <section className="panel op-block">
            <h2>Reserve materials</h2>
            <form onSubmit={reserve}>
              <fieldset disabled={busy} className="op-inputs">
                <label>
                  Production order
                  <input
                    value={jobId}
                    onChange={(e) => setId(e.target.value.toUpperCase())}
                    required
                    maxLength={32}
                    pattern="[A-Z0-9][A-Z0-9_.\-]*"
                    placeholder="MO-1001"
                  />
                </label>
                <label>
                  Product and revision
                  <select
                    value={choice}
                    onChange={(e) => choose(Number(e.target.value))}
                  >
                    {designs.map((d, i) => (
                      <option key={i} value={i}>
                        {d.model} · {d.revision}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Units
                  <input
                    required
                    type="number"
                    min={1}
                    max={1000000}
                    value={quantity}
                    onChange={(e) => setQuantity(e.target.value)}
                  />
                </label>
                <button
                  className="primary"
                  disabled={!valid || n > capacity || !!pending}
                >
                  Reserve parts <ArrowRight />
                </button>
              </fieldset>
              <details open={valid && n > capacity}>
                <summary>
                  <ChevronDown />
                  Capacity of {num(capacity)} units · {parts.length} components{" "}
                  {valid && n > capacity && " · Insufficient stock"}
                </summary>
                <div className="scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Part</th>
                        <th>Available</th>
                        <th>Required</th>
                        <th>After reservation</th>
                      </tr>
                    </thead>
                    <tbody>
                      {parts.map((p) => (
                        <tr key={p.sku}>
                          <td>
                            {p.name}
                            <small>{p.sku}</small>
                          </td>
                          <td>{num(p.available)}</td>
                          <td>{valid ? num(p.need) : "—"}</td>
                          <td className={p.need > p.available ? "red" : ""}>
                            {!valid
                              ? "—"
                              : p.need > p.available
                                ? num(p.need - p.available) + " short"
                                : num(p.available - p.need)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            </form>
          </section>
        ) : (
          <p className="hint">
            Create a revision in Build planner to reserve components.
          </p>
        ))}
      {message && (
        <p className="op-message" aria-live="polite">
          {message}
        </p>
      )}
      {error && <p role="alert">{error}</p>}
      <section className="panel">
        <div className="toolbar">
          <h2>Production register</h2>
          <select
            aria-label="Order status"
            value={filter}
            disabled={busy}
            onChange={(e) => {
              setFilter(e.target.value);
              select(undefined);
              setError("");
            }}
          >
            {["All", "Reserved", "Completed", "Cancelled", "Reversed"].map(
              (s) => (
                <option key={s}>{s}</option>
              ),
            )}
          </select>
        </div>
        {!visible.length && (
          <div className="empty">No production orders in this view.</div>
        )}
        {visible.map((job) => (
          <div className="op-row" key={job.id}>
            <div className="split">
              <div>
                <strong>
                  {job.id} · {job.model}
                </strong>
                <small>
                  Rev {job.revision} · {num(job.quantity)} units ·{" "}
                  {day(job.updated_at)}
                </small>
              </div>
              <div className="actions">
                <span
                  className={
                    "tag " +
                    (job.state === "Completed"
                      ? "Approved"
                      : job.state === "Reserved"
                        ? "Ready"
                        : "Awaiting")
                  }
                >
                  <i />
                  {job.state}
                </span>
                {job.state === "Reserved" && can("receive") && (
                  <button
                    disabled={busy}
                    onClick={() => prompt(job, "complete")}
                  >
                    Complete
                  </button>
                )}
                {job.state === "Reserved" && can("design") && (
                  <button disabled={busy} onClick={() => prompt(job, "cancel")}>
                    Cancel
                  </button>
                )}
                {job.state === "Completed" && can("manage") && (
                  <button
                    disabled={busy}
                    onClick={() => prompt(job, "reverse")}
                  >
                    Reverse
                  </button>
                )}
              </div>
            </div>
            {pending?.job.id === job.id && (
              <form
                key={pending.action}
                onSubmit={apply}
                className="op-confirm"
              >
                <p>{actions[pending.action][1]}</p>
                {pending.action !== "complete" && (
                  <label>
                    Reason
                    <input
                      name="reason"
                      required
                      maxLength={80}
                      pattern=".*\S.*"
                    />
                  </label>
                )}
                <footer>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => select(undefined)}
                  >
                    Back
                  </button>
                  <button className="primary" disabled={busy}>
                    {actions[pending.action][0]}
                  </button>
                </footer>
              </form>
            )}
            <details>
              <summary>
                <ChevronDown />
                Components and history
              </summary>
              <small>
                Created by @{job.creator} on {day(job.created_at)} · Last
                updated by @{job.updated_by}
                {job.reason && " · " + job.reason}
              </small>
              <div className="scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Part</th>
                      <th>Required</th>
                      <th>
                        Receipt lots{" "}
                        {job.state === "Reversed" ? "restored" : "used"}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {job.parts.map((p) => (
                      <tr key={p.sku}>
                        <td>
                          {p.name}
                          <small>{p.sku}</small>
                        </td>
                        <td>{num(p.units)}</td>
                        <td>
                          {p.lots
                            .map((l) => l.id + " × " + num(l.units))
                            .join(", ") || "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </div>
        ))}
      </section>
      <p className="hint">
        Completion uses the oldest recorded receipts first. Production changes
        stock quantities and component value. The purchase journal stays
        separate.
      </p>
    </div>
  );
}

function rate(part: number, total: number) {
  return total ? Math.round((part / total) * 100) + "%" : "—";
}

export function Suppliers({
  company,
  companyName,
  report,
  inspect,
}: {
  company?: string;
  companyName: string;
  report: SupplyReport;
  inspect: (id: string) => void;
}) {
  const [supplier, setSupplier] = useState("");
  const [openOnly, toggle] = useState(false);
  const { model, suppliers, deliveries } = report;
  const visible = deliveries.filter(
    (o) =>
      (!supplier || o.supplier === supplier) && (!openOnly || o.pending > 0),
  );
  const closed = deliveries.filter((o) => !o.pending);
  const onTime = closed.filter((o) => o.delay === 0).length;
  const overdue = deliveries.filter((o) => o.pending && o.delay).length;
  const predicted = deliveries.filter((o) => o.risk !== null).length;
  return (
    <div className="operations">
      <section className="stats finance">
        <article>
          <span>
            <Check />
            On time
          </span>
          <b>{rate(onTime, closed.length)}</b>
          <small>
            {onTime} of {closed.length} completed orders
          </small>
        </article>
        <article>
          <span>
            <Truck />
            Overdue
          </span>
          <b>{overdue}</b>
          <small>Open past the promised date</small>
        </article>
        <article>
          <span>
            <Package />
            Active suppliers
          </span>
          <b>{suppliers.length}</b>
          <small>As of {day(report.today)} · IST</small>
        </article>
      </section>
      <section className="panel">
        <div className="toolbar">
          <h2>Delivery performance</h2>
          {company ? <DeliveryHistory company={company} companyName={companyName} /> : <small>Select a supplier to see its orders</small>}
        </div>
        {suppliers.length ? (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  {[
                    "Supplier",
                    "On time",
                    "Completed",
                    "Open",
                    "Overdue",
                    "Avg. days late",
                    "Planning buffer",
                  ].map((s) => (
                    <th key={s}>{s}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {suppliers.map((s) => (
                  <tr
                    key={s.supplier}
                    className={supplier === s.supplier ? "chosen" : ""}
                  >
                    <td>
                      <button
                        className="link"
                        onClick={() => {
                          setSupplier(
                            supplier === s.supplier ? "" : s.supplier,
                          );
                          toggle(false);
                        }}
                      >
                        {s.supplier}
                      </button>
                    </td>
                    <td>
                      <div className="op-rate">
                        {s.completed > 0 && (
                          <progress value={s.on_time} max={s.completed} />
                        )}
                        {rate(s.on_time, s.completed)}
                      </div>
                    </td>
                    <td>{s.completed}</td>
                    <td>{s.open}</td>
                    <td className={s.overdue ? "red" : ""}>{s.overdue}</td>
                    <td>
                      {s.completed > s.on_time
                        ? (s.late_days / (s.completed - s.on_time)).toFixed(1)
                        : "—"}
                    </td>
                    <td>
                      {s.forecast?.buffer != null ? <>
                        <strong>{s.forecast.buffer ? "+" + s.forecast.buffer + (s.forecast.buffer === 1 ? " day" : " days") : "Use promised date"}</strong>
                        <small>{s.forecast.checks} checks · {s.forecast.error_days}d average error vs {s.forecast.promised_error}d promised</small>
                      </> : <>
                        <small>{(s.forecast?.checks ?? 0) < 5 ? "More history needed" : "Use promised date"}</small>
                        {s.forecast?.reason === "recent_no_gain" && <small>No improvement in the last {s.forecast.recent_checks} checks</small>}
                      </>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="empty">
            Create a purchase order to start tracking suppliers.
          </p>
        )}
      </section>
      <section className="panel">
        <div className="toolbar">
          <h2>Delivery history</h2>
          <div className="actions">
            <select
              aria-label="Supplier"
              value={supplier}
              onChange={(e) => setSupplier(e.target.value)}
            >
              <option value="">All suppliers</option>
              {suppliers.map((s) => (
                <option key={s.supplier}>{s.supplier}</option>
              ))}
            </select>
            <button aria-pressed={openOnly} onClick={() => toggle(!openOnly)}>
              {openOnly ? "Show all orders" : "Open only"}
            </button>
          </div>
        </div>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {[
                  "Order",
                  "Supplier",
                  "Promised",
                  "Expected by",
                  "Delivered in full",
                  "Delivery",
                  "Delay risk",
                ].map((s) => (
                  <th key={s}>{s}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {visible.map((o) => (
                <tr key={o.id}>
                  <td>
                    <button className="link" onClick={() => inspect(o.id)}>
                      {o.id}
                    </button>
                  </td>
                  <td>{o.supplier}</td>
                  <td>{day(o.due)}</td>
                  <td>{o.expected?day(o.expected):"—"}</td>
                  <td>
                    {o.delivered
                      ? day(o.delivered) + (o.estimated ? " *" : "")
                      : num(o.pending) + " outstanding"}
                  </td>
                  <td>
                    <span
                      className={
                        "tag " +
                        (o.delay ? "On" : o.pending ? "Ready" : "Approved")
                      }
                    >
                      <i />
                      {o.delay
                        ? o.delay + "d " + (o.pending ? "overdue" : "late")
                        : o.pending
                          ? "Open"
                          : "On time"}
                    </span>
                  </td>
                  <td>
                    {!o.pending || o.delay
                      ? "—"
                      : o.risk === null
                        ? "Insufficient evidence"
                        : rate(o.risk, 1)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!visible.length && <p className="empty">No matching orders.</p>}
        <div className="foot">
          A delivery counts once all lines arrive.{" "}
          {deliveries.some((o) => o.estimated) &&
            "* Earlier receipts use the recorded date."}
        </div>
      </section>
      <section className="panel op-block">
        <h2>Delay forecasts</h2>
        <p>
          {model.enabled
            ? predicted +
              " open orders scored from " +
              model.training +
              " historical purchases."
            : "Risk scoring paused. " +
              model.training +
              " eligible deliveries and " +
              model.tested +
              " historical checks."}
        </p>
        <details>
          <summary>
            <ChevronDown />
            How forecasts are evaluated
          </summary>
          <p>
            We estimate the chance of a late delivery from supplier and promised
            lead time. Each historical check uses only deliveries recorded
            before the order date. Overdue orders show actual days overdue.
          </p>
          <p>
            Scoring needs 20 eligible completed orders, at least three late,
            three on time and three from the same supplier. At least five
            historical checks must collectively beat the overall late rate.
          </p>
          <p>
            An expected date adds the supplier’s median delay across up to 30 recent
            completed deliveries. We start testing after five deliveries and display
            dates after at least five checks. The estimate must reduce average
            date error both overall and in the latest ten checks (or all checks
            if fewer). Early arrivals count as errors too. Overdue orders show
            the actual delay instead.
          </p>
          {model.brier !== null && model.baseline !== null && (
            <p>
              Brier score · Model {model.brier.toFixed(3)} · Baseline{" "}
              {model.baseline.toFixed(3)} · Lower is better.
            </p>
          )}
        </details>
      </section>
    </div>
  );
}
