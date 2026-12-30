"use client";
import { useState, useEffect, useCallback } from "react";
import {
  Boxes,
  PackageCheck,
  ClipboardList,
  Layers,
  ReceiptText,
  ArrowRight,
  Plus,
  Package,
  RotateCcw,
  Scale,
  Search,
  ChevronRight,
  Download,
  Check,
  Factory,
  TriangleAlert,
  CircleCheck,
  Truck,
  RefreshCw,
  Building2,
  BookOpen,
  Users,
  Settings,
  LogOut,
  ClipboardCheck,
  ChartNoAxesColumn,
  LayoutDashboard,
  Tags,
  ShoppingBag,
  ContactRound,
  Files,
  UserCheck,
  ChartColumn,
  DatabaseBackup,
  MessagesSquare,
} from "lucide-react";
import {
  api,
  type Workspace,
  type User,
  type Order,
  type Plan,
  money,
  num,
  day,
  total,
  remaining,
  sum,
} from "./data";
import { NewDocument, RecordForm } from "./forms";

import { Gate, Account, Team, roles } from "./access";
import { Production, Suppliers, type Selection } from "./operations";
import { Ledger } from "./ledger";
import { Dialog } from "./dialog";
import { FinishedGoods, Returns, Reconciliation } from "./registers";
import { Overview, Products, Sales } from "./commerce";
import { Office } from "./office";
import { Assistant } from "./assistant";
const views = [
  [
    "Purchase orders",
    ClipboardList,
    "Manage orders, deliveries and supplier invoices.",
  ],
  ["Deliveries", Truck, "Track incoming parts and record partial shipments."],
  [
    "Inventory",
    Boxes,
    "Track stock on hand, active reservations and incoming parts.",
  ],
  [
    "Build planner",
    Factory,
    "Check a production target against a design revision and available parts.",
  ],
  [
    "Invoice review",
    ReceiptText,
    "Compare each supplier invoice with its order and receipts.",
  ],
  [
    "Purchase journal",
    BookOpen,
    "Post approved invoices and review both sides of each entry.",
  ],
  [
    "Employees",
    Users,
    "Manage employee roles, activation codes and access history.",
  ],
  ["Workspace", Settings, "Manage your company and account."],
  [
    "Production orders",
    ClipboardCheck,
    "Reserve components and record completed builds.",
  ],
  [
    "Suppliers",
    ChartNoAxesColumn,
    "Compare delivery dates with the dates promised on purchase orders.",
  ],
  [
    "Finished goods",
    Package,
    "Track completed batches, original receipt lots and unit costs.",
  ],
  [
    "Supplier returns",
    RotateCcw,
    "Return available parts to suppliers and track credit notes.",
  ],
  [
    "Reconciliation",
    Scale,
    "Compare receipts after returns with the purchase journal by order.",
  ],
  [
    "Dashboard",
    LayoutDashboard,
    "Current stock, production costs and work that needs attention.",
  ],
  [
    "Products",
    Tags,
    "Manage components and finished products for this company.",
  ],
  [
    "Sales orders",
    ShoppingBag,
    "Reserve finished products, dispatch orders in stages and record returns.",
  ],
  [
    "Contacts",
    ContactRound,
    "Company billing details, customers and suppliers.",
  ],
  [
    "GST invoices",
    Files,
    "Invoice customer orders and track payments in Indian rupees.",
  ],
  [
    "Attendance & pay",
    UserCheck,
    "Record attendance, review monthly earnings and track salary payments.",
  ],
  [
    "Profit & loss",
    ChartColumn,
    "Monthly management statement based on recorded invoices and costs.",
  ],
  [
    "Backups",
    DatabaseBackup,
    "Check local snapshots and recover to a separate database.",
  ],
  [
    "Ask EnterpriseOS",
    MessagesSquare,
    "Ask about company records available to your role.",
  ],
] as const;
type Mode = "order" | "design" | "detail" | "bill" | "receive" | "approve";
const filters = [
  "All orders",
  "On hold",
  "Ready",
  "Awaiting invoice",
  "Approved",
];

function Status({ s }: { s: string }) {
  return (
    <span className={"tag " + s.split(" ")[0]}>
      <i />
      {s}
    </span>
  );
}
function Detail({
  o,
  open,
  finance,
  receive,
}: {
  o: Order;
  open: (m: Mode) => void;
  finance: boolean;
  receive: boolean;
}) {
  return (
    <>
      <div className="split">
        <h2>{o.supplier}</h2>
        <Status s={o.status} />
      </div>
      <p>
        Recorded {day(o.created_at)} · Due {day(o.due)}
      </p>
      {o.issues.length > 0 && (
        <div className="warning">
          <strong>
            <TriangleAlert /> Review needed
          </strong>
          {o.issues.map((a) => (
            <div key={a}>{a}</div>
          ))}
        </div>
      )}
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Component</th>
              <th>Ordered</th>
              <th>Received</th>
              {finance && <th>Billed</th>}
            </tr>
          </thead>
          <tbody>
            {o.lines.map((l) => (
              <tr key={l.sku}>
                <td>
                  {l.name}
                  <small>{l.sku}</small>
                </td>
                <td>
                  {num(l.units)}
                  {finance && <small>{money(l.price)} each</small>}
                </td>
                <td>
                  {num(l.received)}
                  {l.returned > 0 && <small>{num(l.returned)} returned</small>}
                </td>
                {finance && (
                  <td>
                    {l.billed ?? "—"}
                    <small>
                      {l.bill_price ? money(l.bill_price) + " each" : ""}
                    </small>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {finance && (
        <div className="ledger">
          <div>
            Purchase order <b>{money(o.ordered_value)}</b>
          </div>
          <div>
            Received value <b>{money(o.received_value)}</b>
          </div>
          {o.invoice && (
            <>
              <div>
                {o.invoice} <b>{money(o.billed_value)}</b>
              </div>
              <div>
                Invoice minus received <b>{money(o.variance!)}</b>
              </div>
            </>
          )}
        </div>
      )}
      <h3>Goods receipts</h3>
      {o.receipts.length ? (
        o.receipts.map((r) => (
          <p className="event" key={r.id + r.sku}>
            <PackageCheck />
            {r.id} · {num(r.units)} × {r.sku}{" "}
            <span>{day(r.delivered_on || r.created_at)}</span>
          </p>
        ))
      ) : (
        <p>No deliveries recorded.</p>
      )}
      {o.lines.some((l) => l.returned > 0) && (
        <p className="warning">
          Receipts show original deliveries. Returns{" "}
          {finance ? "of " + money(o.returned_value) + " " : ""}are tracked
          separately in Supplier returns.
        </p>
      )}
      {o.reviewed_at && (
        <p className="event">
          <CircleCheck />
          Approved {day(o.reviewed_at)} · No payment made
        </p>
      )}
      <footer>
        {finance && !o.invoice && (
          <button onClick={() => open("bill")}>Record invoice</button>
        )}
        {receive && remaining(o) > 0 && (
          <button className="primary" onClick={() => open("receive")}>
            Record receipt
          </button>
        )}
        {finance && o.status === "Ready" && (
          <button className="primary" onClick={() => open("approve")}>
            Review invoice
          </button>
        )}
      </footer>
    </>
  );
}

function Planner({
  data,
  queue,
}: {
  data: Workspace;
  queue: (s: Selection) => void;
}) {
  const [target, setTarget] = useState("200"),
    [which, setWhich] = useState(0);
  const design = data.designs[which] || data.designs[0];
  const [plan, setPlan] = useState<Plan>(),
    [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    setPlan(undefined);
    setError("");
    if (!design) return;
    const n = Number(target);
    if (n < 1 || n > 1e6 || !Number.isInteger(n)) {
      setError("Enter a whole number from 1 to 10,00,000.");
      return;
    }
    const q = new URLSearchParams({
      model: design.model,
      revision: design.revision,
      quantity: target,
    });
    api<Plan>("plan?" + q)
      .then((p) => {
        if (current) setPlan(p);
      })
      .catch((e) => {
        if (current) setError(e.message);
      });
    return () => {
      current = false;
    };
  }, [design, target]);
  if (!design)
    return (
      <div className="empty">
        Add a component in Products before saving your first design.
      </div>
    );
  return (
    <section className="panel plan">
      <div className="fields">
        <label>
          Model and revision
          <select value={which} onChange={(e) => setWhich(+e.target.value)}>
            {data.designs.map((d, i) => (
              <option key={i} value={i}>
                {d.model} · Rev {d.revision}
              </option>
            ))}
          </select>
        </label>
        <label>
          Production target
          <input
            type="number"
            min="1"
            max="1000000"
            value={target}
            onChange={(e) => setTarget(e.target.value)}
          />
        </label>
      </div>
      {error && <p role="alert">{error}</p>}
      {plan && (
        <>
          <div className="build">
            <div>
              <small>Buildable now</small>
              <b>
                {num(plan.feasible)} / {num(+target)}
              </b>
            </div>
            <div>
              <small>Units waiting on parts</small>
              <b>{num(+target - plan.feasible)}</b>
            </div>
            <div>
              <small>Maximum from available stock</small>
              <b>{num(plan.capacity)}</b>
            </div>
          </div>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  {[
                    "Component",
                    "Per unit",
                    "Needed",
                    "Available",
                    "Short now",
                    "Incoming",
                    "Still to buy",
                  ].map((s) => (
                    <th key={s}>{s}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {plan.parts.map((p) => (
                  <tr key={p.sku}>
                    <td>
                      {p.name}
                      <small>{p.sku}</small>
                    </td>
                    <td>{p.per_unit}</td>
                    <td>{num(p.required)}</td>
                    <td>{num(p.available)}</td>
                    <td className={p.short ? "red" : ""}>{num(p.short)}</td>
                    <td>{num(p.inbound)}</td>
                    <td>{num(p.to_buy)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="hint">
            Capacity excludes reserved and consumed parts. Incoming units count
            only after receipt.
          </p>
          <footer className="plan-action">
            <button
              className="primary"
              disabled={plan.feasible !== Number(target)}
              onClick={() =>
                queue({
                  model: design.model,
                  revision: design.revision,
                  quantity: Number(target),
                })
              }
            >
              Prepare production order <ArrowRight />
            </button>
          </footer>
        </>
      )}
    </section>
  );
}

function exportCsv(orders: Order[]) {
  const header = [
    "Order",
    "Supplier",
    "SKU",
    "Due",
    "Ordered units",
    "Received units",
    "Returned units",
    "Invoice",
    "Billed units",
    "Order price INR",
    "Billed price INR",
    "Status",
  ];
  const rows = orders.flatMap((o) =>
    o.lines.map((l) => [
      o.id,
      o.supplier,
      l.sku,
      o.due,
      l.units,
      l.received,
      l.returned,
      o.invoice,
      l.billed,
      l.price / 100,
      l.bill_price ? l.bill_price / 100 : "",
      o.status,
    ]),
  );
  const csv = [header, ...rows]
    .map((row) =>
      row
        .map((v) => {
          const s = String(v ?? "");
          return (
            '"' +
            (/^[\s]*[=+@-]/.test(s) ? "'" : "") +
            s.replaceAll('"', '""') +
            '"'
          );
        })
        .join(","),
    )
    .join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8" }),
  );
  a.download = "enterpriseos-orders.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

export default function Page() {
  return <Gate>{(user) => <Dashboard user={user} />}</Gate>;
}
function Dashboard({ user }: { user: User }) {
  const can = (permission: string) => user.permissions.includes(permission);
  const finance = can("finance");
  const start = 13;
  const visibleTabs = [
    finance,
    can("receive"),
    can("stock"),
    can("design"),
    finance,
    finance,
    can("manage"),
    true,
    can("stock"),
    can("read"),
    can("stock") || finance,
    can("read"),
    finance,
    true,
    true,
    can("sell") || can("dispatch") || finance,
    can("directory"),
    finance,
    can("payroll"),
    finance,
    can("backup"),
    true,
  ];
  const [selection, setSelection] = useState<Selection>();
  async function signOut() {
    try {
      await api("auth/logout", {});
      location.reload();
    } catch {
      setError("Could not sign out. Try again.");
    }
  }
  const [data, setData] = useState<Workspace>(),
    [view, setView] = useState(start),
    [filter, setFilter] = useState(0);
  const [search, setSearch] = useState(""),
    [selected, setSelected] = useState(""),
    [modal, setModal] = useState<Mode>();
  const [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [busy, setBusy] = useState(false);
  const reload = useCallback(async () => {
    setError("");
    try {
      setData(await api<Workspace>("workspace"));
    } catch {
      setError(
        "Could not refresh the workspace. Check the local server and retry.",
      );
    }
  }, []);
  useEffect(() => {
    void reload();
  }, [reload]);
  useEffect(() => {
    if (notice) {
      const h = setTimeout(() => setNotice(""), 3200);
      return () => clearTimeout(h);
    }
  }, [notice]);
  function go(i: number) {
    setView(i);
    setSelection(undefined);
    setFilter(0);
    setSearch("");
    setError("");
  }
  function show(m?: Mode) {
    if (!busy) {
      setError("");
      setModal(m);
    }
  }
  async function save(path: string, body: unknown) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await api(path, body);
      setModal(undefined);
      if (path === "orders") go(0);
      if (path === "designs") go(3);
      setNotice(
        {
          order: "Purchase order created",
          design: "Design revision saved",
          bill: "Invoice recorded",
          receive: "Stock updated",
          approve: "Review saved",
          detail: "Saved",
        }[modal!],
      );
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save.");
    } finally {
      setBusy(false);
    }
  }
  if (!data)
    return (
      <main className="empty">
        {error ? (
          <>
            <p>{error}</p>
            <button onClick={reload}>Retry</button>
          </>
        ) : (
          "Opening EnterpriseOS…"
        )}
      </main>
    );
  const orders = data.orders,
    order = orders.find((o) => o.id === selected);
  const visible = orders.filter((o) =>
    view === 1 ? !!remaining(o) : view === 4 ? !!o.invoice : true,
  );
  const query = search.toLowerCase().trim();
  const matches = (s: string) => s.toLowerCase().includes(query);
  const result = visible.filter(
    (o) =>
      (filter === 0 || o.status === filters[filter]) &&
      matches(
        [
          o.id,
          o.supplier,
          o.invoice,
          ...o.lines.map((l) => l.name + " " + l.sku),
        ].join(" "),
      ),
  );
  const stock = data.stock.filter((p) => matches(p.name + " " + p.sku));
  const held = orders.filter((o) => o.status === "On hold"),
    ready = orders.filter((o) => o.status === "Ready");
  const inbound = orders.filter((o) => remaining(o) > 0);
  const pct = Math.round(
    (100 * sum(orders, "received_value")) / (sum(orders, "ordered_value") || 1),
  );
  const modalTitle = {
    order: "New purchase order",
    design: "New design revision",
    detail: order?.id || "",
    bill: "Record invoice",
    receive: "Record receipt",
    approve: "Approve invoice review",
  };
  const select = (o: Order, m: Mode = "detail") => {
    setSelected(o.id);
    show(m);
  };
  return (
    <div className="app">
      <aside>
        <div className="logo">
          <span>
            <Layers />
          </span>
          EnterpriseOS
        </div>
        <div className="company">
          <Building2 />
          <div>
            {user.company}
            <small>{roles[user.role]}</small>
          </div>
        </div>
        <nav>
          {[
            13, 21, 14, 16, 15, 17, 19, 0, 1, 11, 9, 2, 3, 8, 10, 4, 5, 12, 18,
            6, 20, 7,
          ].map((i) => {
            const [title, Icon] = views[i];
            return (
              visibleTabs[i] && (
                <button
                  key={title}
                  aria-label={title}
                  aria-current={view === i ? "page" : undefined}
                  className={view === i ? "active" : ""}
                  onClick={() => go(i)}
                >
                  <Icon />
                  {title}
                  {i === 8 && data.jobs.some((j) => j.state === "Reserved") && (
                    <em>
                      {data.jobs.filter((j) => j.state === "Reserved").length}
                    </em>
                  )}
                  {i === 4 && held.length > 0 && <em>{held.length}</em>}
                </button>
              )
            );
          })}
        </nav>
        <div className="identity">
          <b>
            {user.name
              .split(/\s+/)
              .slice(0, 2)
              .map((n) => n[0])
              .join("")
              .toUpperCase()}
          </b>
          <div>
            {user.name}
            <small>@{user.login}</small>
          </div>
          <button
            className="icon"
            aria-label="Sign out"
            title="Sign out"
            onClick={signOut}
          >
            <LogOut />
          </button>
        </div>
      </aside>
      <main>
        <header className="bar">
          <span>
            {user.company} <ChevronRight /> <b>{views[view][0]}</b>
          </span>
          <div>
            <small>
              <i />
              {data.database === "postgresql" ? "PostgreSQL" : "SQLite"}
            </small>
            <button aria-label="Refresh" className="icon" onClick={reload}>
              <RefreshCw />
            </button>
          </div>
        </header>
        <div className="content">
          {user.training && (
            <div className="training-flag" role="note">
              <TriangleAlert aria-hidden="true" />
              <span><strong>Training company</strong> · Entries here stay with the examples.
                {user.role === "owner" && " Use Workspace to switch to your business."}</span>
            </div>
          )}
          <div className="title">
            <div>
              <h1>{views[view][0]}</h1>
              <p>
                {view === 13
                  ? data.user.company +
                    " · " +
                    roles[user.role] +
                    " · " +
                    day(data.today)
                  : view === 14 && !can("catalog")
                    ? "Check available quantities and product details."
                    : view === 15 && user.role === "sales"
                      ? "Book available stock and track your own orders."
                      : view === 15 && !can("sell")
                        ? "Check quantities, confirm shipments and receive customer returns."
                        : view === 2 && !finance
                          ? "Track received stock and incoming parts."
                          : view === 10 && !finance
                            ? "Review finished quantities by batch and design revision."
                            : view === 11 && !finance
                              ? "Record returns against unreserved receipt quantities."
                              : views[view][2]}
              </p>
            </div>
            <div className="actions">
              {finance && [0, 1, 4].includes(view) && (
                <button
                  disabled={!result.length}
                  onClick={() => exportCsv(result)}
                >
                  <Download />
                  Export
                </button>
              )}
              {view === 3 ? (
                <button
                  disabled={!data.stock.length}
                  className="primary"
                  onClick={() => show("design")}
                >
                  <Plus />
                  New revision
                </button>
              ) : (
                can("buy") &&
                view < 5 && (
                  <button className="primary" onClick={() => show("order")}>
                    <Plus />
                    New order
                  </button>
                )
              )}
            </div>
          </div>
          {!modal && error && <p role="alert">{error}</p>}
          {view === 1 && (
            <section className="stats finance">
              <article>
                <span>Open deliveries</span>
                <b>{inbound.length}</b>
              </article>
              <article>
                <span>Units outstanding</span>
                <b>{num(inbound.reduce((s, o) => s + remaining(o), 0))}</b>
              </article>
              <article>
                <span>Components tracked</span>
                <b>{stock.length}</b>
              </article>
            </section>
          )}
          {view === 0 && (
            <section className="stats">
              <article>
                <span>
                  <ClipboardList />
                  Order value
                </span>
                <b>{money(sum(orders, "ordered_value"))}</b>
                <small>{orders.length} purchase orders</small>
              </article>
              <article>
                <span>
                  <PackageCheck />
                  Received value
                </span>
                <b>{money(sum(orders, "received_value"))}</b>
                <small>
                  {pct}% received <progress value={pct} max="100" />
                </small>
              </article>
              <article>
                <span>
                  <Truck />
                  Open deliveries
                </span>
                <b>{inbound.length}</b>
                <small>
                  {num(inbound.reduce((s, o) => s + remaining(o), 0))} units
                  outstanding
                </small>
              </article>
              <article>
                <span>
                  <TriangleAlert />
                  Invoices on hold
                </span>
                <b>{held.length}</b>
                <small className="red">
                  {money(
                    held.reduce((s, o) => s + Math.abs(o.variance || 0), 0),
                  )}{" "}
                  absolute variance
                </small>
              </article>
            </section>
          )}
          {view === 4 && (
            <section className="stats finance">
              {[
                ["On hold", held],
                ["Ready for review", ready],
                ["Approved", orders.filter((o) => o.status === "Approved")],
              ].map(([label, set]) => (
                <article key={String(label)}>
                  <span>{String(label)}</span>
                  <b>{money(sum(set as Order[], "billed_value"))}</b>
                  <small>{set.length} invoices</small>
                </article>
              ))}
            </section>
          )}
          <Assistant
            data={data}
            page={views[view][0]}
            inline={view === 21}
            go={(title) => {
              const index = views.findIndex(([name]) => name === title);
              if (index >= 0 && visibleTabs[index]) {
                go(index);
                void reload();
                window.scrollTo(0, 0);
              }
            }}
          />
          {view === 21 ? null : view >= 16 ? (
            <Office
              key={view}
              view={view}
              data={data}
              reload={reload}
              go={go}
            />
          ) : view === 13 ? (
            <Overview data={data} go={go} />
          ) : view === 14 ? (
            <Products data={data} reload={reload} />
          ) : view === 15 ? (
            <Sales data={data} reload={reload} go={go} />
          ) : view === 10 ? (
            <FinishedGoods data={data} reload={reload} />
          ) : view === 11 ? (
            <Returns data={data} reload={reload} />
          ) : view === 12 ? (
            <Reconciliation
              data={data}
              inspect={(id) => {
                const item = orders.find((o) => o.id === id);
                if (item) select(item);
              }}
              go={go}
            />
          ) : view === 8 ? (
            <Production data={data} selection={selection} reload={reload} />
          ) : view === 9 && data.suppliers ? (
            <Suppliers
              key={data.user.org}
              company={can("buy") ? data.user.org : undefined}
              companyName={data.user.company}
              report={data.suppliers}
              inspect={(id) => {
                const order = orders.find((o) => o.id === id);
                if (order) select(order);
              }}
            />
          ) : view === 7 ? (
            <Account user={user} />
          ) : view === 6 ? (
            <Team user={user} />
          ) : view === 5 ? (
            <Ledger orders={orders} />
          ) : view === 3 ? (
            <Planner
              data={data}
              queue={(s) => {
                go(8);
                setSelection(s);
              }}
            />
          ) : (
            <section className="panel">
              <div className="toolbar">
                <label className="search">
                  <Search />
                  <input
                    type="search"
                    aria-label="Search"
                    placeholder={
                      view === 2
                        ? "Search parts or SKUs"
                        : "Search orders, suppliers or SKUs"
                    }
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                  />
                </label>
                {finance && view !== 2 && (
                  <select
                    aria-label="Invoice status"
                    value={filter}
                    onChange={(e) => setFilter(Number(e.target.value))}
                  >
                    {filters.map((s, i) =>
                      view === 4 && i === 3 ? null : (
                        <option key={s} value={i}>
                          {i === 0 ? "All statuses" : s}
                        </option>
                      ),
                    )}
                  </select>
                )}
              </div>
              <div className="scroll">
                {view === 2 ? (
                  <table>
                    <thead>
                      <tr>
                        {[
                          "Part",
                          "SKU",
                          "On hand",
                          "Reserved",
                          "Available",
                          "Consumed",
                          "Returned",
                          "Incoming",
                          "Corrections",
                          ...(finance ? ["Stock value"] : []),
                        ].map((t) => (
                          <th key={t}>{t}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {stock.map((s) => (
                        <tr key={s.sku}>
                          <td>{s.name}</td>
                          <td>{s.sku}</td>
                          <td>{num(s.on_hand)}</td>
                          <td>{num(s.reserved)}</td>
                          <td>
                            <strong>{num(s.available)}</strong>
                          </td>
                          <td>{num(s.consumed)}</td>
                          <td>{num(s.returned)}</td>
                          <td>{num(s.inbound)}</td>
                          <td>{num(s.adjustment)}</td>
                          {finance && <td>{money(s.value)}</td>}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <table>
                    <thead>
                      <tr>
                        {[
                          view === 4 ? "Invoice" : "Order",
                          "Supplier / part",
                          "Due date",
                          "Received",
                          ...(finance
                            ? [
                                view === 4 ? "Variance" : "Order value",
                                "Invoice status",
                              ]
                            : ["Outstanding", "Delivery"]),
                          "",
                        ].map((t) => (
                          <th key={t}>{t}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {result.map((o) => (
                        <tr
                          className="clickable"
                          key={o.id}
                          onClick={() => select(o)}
                        >
                          <td>
                            <button
                              className="link"
                              onClick={(e) => {
                                e.stopPropagation();
                                select(o);
                              }}
                            >
                              {view === 4 ? o.invoice : o.id}
                            </button>
                            {view === 4 && <small>{o.id}</small>}
                          </td>
                          <td>
                            <strong>{o.supplier}</strong>
                            <small>
                              {o.lines[0].name}
                              {o.lines.length > 1
                                ? " + " + (o.lines.length - 1)
                                : ""}
                            </small>
                          </td>
                          <td>{day(o.due)}</td>
                          <td>
                            {num(total(o, "received"))}{" "}
                            <span className="muted">
                              / {num(total(o, "units"))}
                            </span>
                            <progress
                              max={total(o, "units")}
                              value={total(o, "received")}
                            />
                          </td>
                          <td>
                            {finance
                              ? money(
                                  view === 4 ? o.variance! : o.ordered_value,
                                )
                              : num(remaining(o))}
                          </td>
                          <td>
                            <Status s={o.status} />
                          </td>
                          <td>
                            {view === 1 ? (
                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  select(o, "receive");
                                }}
                              >
                                Receive
                              </button>
                            ) : (
                              <ChevronRight />
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
              {!(view === 2 ? stock : result).length && (
                <div className="empty">No matching records.</div>
              )}
              <div className="foot">
                {view === 2
                  ? stock.length + " components"
                  : result.length + " of " + visible.length + " orders"}
                <span>
                  {finance
                    ? "INR · Excludes tax and freight"
                    : "Quantities in units"}
                </span>
              </div>
            </section>
          )}
          {view === 4 && (
            <p className="hint">
              Approved invoices appear in the purchase journal for separate
              posting. No payments are sent.
            </p>
          )}
          {view === 0 && can("design") && data.designs.length > 0 && (
            <button className="link jump" onClick={() => go(3)}>
              Check production capacity <ArrowRight />
            </button>
          )}
        </div>
      </main>
      {notice && (
        <div role="status">
          <Check />
          {notice}
        </div>
      )}
      {modal && (
        <Dialog key={modal} title={modalTitle[modal]} close={() => show()}>
          <fieldset disabled={busy}>
            {(modal === "order" || modal === "design") && (
              <NewDocument
                design={modal === "design"}
                data={data}
                save={save}
              />
            )}
            {order && modal === "detail" && (
              <Detail
                o={order}
                open={show}
                finance={finance}
                receive={can("receive")}
              />
            )}
            {order && (modal === "bill" || modal === "receive") && (
              <RecordForm
                today={data.today}
                order={order}
                bill={modal === "bill"}
                save={save}
              />
            )}
            {order && modal === "approve" && (
              <>
                <p>
                  {order.invoice} · {order.supplier} ·{" "}
                  {money(order.billed_value)}
                </p>
                {order.returned_value > 0 && (
                  <p className="warning">
                    The invoice matches the original delivery. Review the{" "}
                    {money(order.returned_value)} returned separately for
                    supplier credit.
                  </p>
                )}
                <p>
                  All lines match. This saves a local review decision only. No
                  payment or journal entry will be made.
                </p>
                <footer>
                  <button onClick={() => show("detail")}>Back</button>
                  <button
                    className="primary"
                    onClick={() => save("orders/" + order.id + "/review", {})}
                  >
                    Confirm review
                  </button>
                </footer>
              </>
            )}
            {error && <p role="alert">{error}</p>}
          </fieldset>
        </Dialog>
      )}
    </div>
  );
}
