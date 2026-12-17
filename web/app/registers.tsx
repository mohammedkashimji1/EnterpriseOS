"use client";
import { useState, useEffect, type FormEvent, type ReactNode } from "react";
import {
  ArrowRight,
  Check,
  Package,
  Plus,
  Search,
  RotateCcw,
  CircleCheck,
} from "lucide-react";
import { api, money, num, day, orderKey, type Workspace } from "./data";
import { Dialog } from "./dialog";

type Props = { data: Workspace; reload: () => Promise<void> };
type Batch = {
  id: string;
  model: string;
  revision: string;
  quantity: number;
  updated_at: string;
  state: string;
  total: number;
  materials: number;
  labour: number;
  overhead: number;
  unit_cost: number;
  version: number;
  history: {
    version: number;
    labour: number;
    overhead: number;
    note: string;
    login: string;
    stamp: string;
  }[];
  lots: {
    receipt_id: string;
    sku: string;
    units: number;
    value: number;
    price: number;
  }[];
};
type Goods = {
  units: number;
  pending: number;
  total: number;
  materials: number;
  batches: Batch[];
};
type Lot = {
  receipt_id: string;
  sku: string;
  limit: number;
  supplier: string;
  price: number;
  order_id: string;
  remaining: number;
};
type Returned = Lot & {
  id: string;
  units: number;
  invoice: string | null;
  reason: string;
  stamp: string;
  amount: number;
  credit: string | null;
  voided_at: string | null;
  void_reason: string | null;
  login: string;
  history: {
    id: string;
    stamp: string;
    login: string;
    reason: string | null;
    reversed_at: string | null;
  }[];
};
type Book = { lots: Lot[]; items: Returned[] };
type Comparison = {
  opening: number;
  components: number;
  materials: number;
  expected: number;
  posted: number;
  gap: number;
  unmatched: number;
  adjustments: number;
  physical_gap: number;
  absolute_gap: number;
  pending_credit: number;
  conversion: number;
  lines: {
    id: string;
    supplier: string;
    invoice: string | null;
    received: number;
    returned: number;
    net: number;
    posted: number;
    gap: number;
    issues: string[];
  }[];
};
const paise = (amount: string) => Math.round(Number(amount) * 100);
const docField = {
  required: true,
  maxLength: 32,
  pattern: "[a-zA-Z0-9][a-zA-Z0-9_.\\-]*",
  title:
    "Begin with a letter or digit. Use only letters, numbers, dots, underscores or dashes.",
};
const priceField = {
  type: "number",
  min: 0,
  max: 10000000000,
  step: "0.01",
  required: true,
};
const contains = (query: string, ...fields: string[]) =>
  fields.join(" ").toLowerCase().includes(query.trim().toLowerCase());

function useReport<T>(path: string, data: Workspace) {
  const [report, set] = useState<{ data: Workspace; result: T }>(),
    [error, fail] = useState(""),
    [revision, retry] = useState(0);
  useEffect(() => {
    let live = true;
    fail("");
    set(undefined);
    api<T>(path)
      .then((r) => {
        if (live) set({ data, result: r });
      })
      .catch((e) => {
        if (live) fail(e.message);
      });
    return () => {
      live = false;
    };
  }, [path, data, revision]);
  const pending = error ? (
    <div className="stack">
      <p role="alert">{error}</p>
      <button onClick={() => retry((v) => v + 1)}>Try again</button>
    </div>
  ) : (
    <p aria-live="polite">Loading records…</p>
  );
  return { result: report?.data === data ? report.result : undefined, pending };
}

function Filter({
  query,
  set,
  hint,
}: {
  query: string;
  set: (q: string) => void;
  hint: string;
}) {
  return (
    <label className="search">
      <Search />
      <input
        type="search"
        aria-label={hint}
        placeholder={hint}
        value={query}
        onChange={(e) => set(e.target.value)}
      />
    </label>
  );
}

function Summary({ values }: { values: [string, string, string][] }) {
  return (
    <section className="stats finance">
      {values.map(([key, value, hint]) => (
        <article key={key}>
          <span>{key}</span>
          <b>{value}</b>
          <small>{hint}</small>
        </article>
      ))}
    </section>
  );
}

function Sheet({
  title,
  submit,
  close,
  save,
  children,
}: {
  title: string;
  submit: string;
  close: () => void;
  save: (form: FormData) => Promise<void>;
  children: ReactNode;
}) {
  const [busy, wait] = useState(false),
    [error, fail] = useState("");
  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const form = new FormData(e.currentTarget);
    wait(true);
    fail("");
    try {
      await save(form);
    } catch (e) {
      fail(
        e instanceof Error
          ? e.message
          : "Unable to save. Check the register before trying again.",
      );
      wait(false);
    }
  }
  return (
    <Dialog
      title={title}
      close={() => {
        if (!busy) close();
      }}
    >
      <form onSubmit={send}>
        <fieldset disabled={busy} className="stack reg-sheet">
          {children}
          {error && <p role="alert">{error}</p>}
          <footer>
            <button type="button" onClick={close}>
              Cancel
            </button>
            <button className="primary" type="submit">
              {busy ? "Saving…" : submit}
            </button>
          </footer>
        </fieldset>
      </form>
    </Dialog>
  );
}

function CostSheet({
  batch: b,
  save,
  close,
}: {
  batch: Batch;
  save: (form: FormData) => Promise<void>;
  close: () => void;
}) {
  const [labour, setLabour] = useState(String(b.labour / 100)),
    [overhead, setOverhead] = useState(String(b.overhead / 100));
  const subtotal = b.materials + paise(labour) + paise(overhead);
  return (
    <Sheet
      title={"Batch costs · " + b.id}
      submit="Save batch costs"
      save={save}
      close={close}
    >
      <div>
        <strong>
          {b.model} · Rev {b.revision}
        </strong>
        <p>
          {num(b.quantity)} finished units. Enter the full batch amounts in
          rupees.
        </p>
      </div>
      <div className="fields">
        <label>
          Labour (₹)
          <input
            {...priceField}
            value={labour}
            name="labour"
            onChange={(e) => setLabour(e.target.value)}
          />
        </label>
        <label>
          Overhead (₹)
          <input
            {...priceField}
            name="overhead"
            value={overhead}
            onChange={(e) => setOverhead(e.target.value)}
          />
        </label>
      </div>
      <label>
        Cost note
        <input
          required
          maxLength={80}
          name="note"
          placeholder="Source or reason for this revision"
        />
      </label>
      <div className="ledger">
        <div>
          Materials used<b>{money(b.materials)}</b>
        </div>
        <div>
          Batch total<b>{money(subtotal)}</b>
        </div>
        <div>
          Cost per unit<b>{money(Math.round(subtotal / b.quantity))}</b>
        </div>
      </div>
      <small>
        Saving replaces the working estimate. Previous versions remain visible.
        The purchase journal stays unchanged.
      </small>
    </Sheet>
  );
}

export function FinishedGoods({ data, reload }: Props) {
  const { result: r, pending } = useReport<Goods>("finished-goods", data);
  const [selected, choose] = useState<Batch>(),
    [query, setQuery] = useState(""),
    [message, note] = useState(""),
    [history, setHistory] = useState(false);
  const finance = data.user.permissions.includes("finance");
  if (!r) return pending;
  const active = r.batches.filter((b) => b.state === "Completed");
  const shown = r.batches.filter(
    (b) =>
      (history || b.state === "Completed") &&
      contains(query, b.id, b.model, b.revision),
  );
  return (
    <div className="stack register">
      {message && (
        <div className="op-message" aria-live="polite">
          {message}
        </div>
      )}
      <Summary
        values={
          finance
            ? [
                [
                  "Finished units",
                  num(r.units),
                  num(active.length) + " completed batches",
                ],
                [
                  "Batch value",
                  money(r.total),
                  money(r.materials) + " in materials",
                ],
                [
                  "Costs to review",
                  num(r.pending),
                  "Batches with materials only",
                ],
              ]
            : [
                ["Finished units", num(r.units), "Completed before dispatch"],
                [
                  "Completed batches",
                  num(active.length),
                  "Across all revisions",
                ],
                [
                  "Reversed batches",
                  num(r.batches.length - active.length),
                  "Excluded from stock",
                ],
              ]
        }
      />
      <section className="panel">
        <div className="toolbar">
          <Filter
            query={query}
            set={setQuery}
            hint="Search batches or products"
          />
          <button aria-pressed={history} onClick={() => setHistory(!history)}>
            {history && <Check />}Include reversed
          </button>
        </div>
        {shown.map((b) => (
          <div key={b.id} className="reg-batch">
            <div className="reg-head">
              <div>
                <strong>
                  {b.model} · Rev {b.revision}
                </strong>
                <small>
                  {b.id} · {day(b.updated_at)}
                </small>
              </div>
              <div>
                <small>Units</small>
                <b>{num(b.quantity)}</b>
              </div>
              {finance && (
                <>
                  <div>
                    <small>Unit cost</small>
                    <b>{money(b.unit_cost)}</b>
                  </div>
                  <div>
                    <small>Batch value</small>
                    <b>{money(b.total)}</b>
                  </div>
                </>
              )}
              {b.state === "Reversed" ? (
                <span className="tag Awaiting">Reversed</span>
              ) : finance ? (
                <button onClick={() => choose(b)}>
                  {b.version ? "Revise costs" : "Add costs"}
                </button>
              ) : (
                <span className="tag Approved">Completed</span>
              )}
            </div>
            {finance && (
              <details>
                <summary>
                  Cost breakdown ·{" "}
                  {b.version ? "Version " + b.version : "Materials only"}
                </summary>
                <div className="scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Component</th>
                        <th>Receipt</th>
                        <th>Units</th>
                        <th>Price</th>
                        <th>Value</th>
                      </tr>
                    </thead>
                    <tbody>
                      {b.lots.map((l) => (
                        <tr key={l.receipt_id + ":" + l.sku}>
                          <td>{l.sku}</td>
                          <td>{l.receipt_id}</td>
                          <td>{num(l.units)}</td>
                          <td>{money(l.price)}</td>
                          <td>{money(l.value)}</td>
                        </tr>
                      ))}
                    </tbody>
                    <tfoot>
                      <tr>
                        <th colSpan={4}>Direct materials</th>
                        <th>{money(b.materials)}</th>
                      </tr>
                    </tfoot>
                  </table>
                </div>
                {b.history.map((c) => (
                  <p className="reg-note" key={c.version}>
                    <strong>v{c.version}</strong> · Labour {money(c.labour)} ·
                    Overhead {money(c.overhead)}
                    <small>
                      {c.note} · {c.login} · {day(c.stamp)}
                    </small>
                  </p>
                ))}
              </details>
            )}
          </div>
        ))}
        {!shown.length && (
          <div className="empty">
            <Package />
            <p>
              {r.batches.length
                ? "No batches match these filters."
                : "Complete a production order to receive a finished batch."}
            </p>
          </div>
        )}
      </section>
      {finance && (
        <small>
          Production totals exclude reversed batches and precede dispatch. See Products for available stock. Unit costs round to the
          nearest paise. Batch totals use the original amounts.
        </small>
      )}
      {selected && (
        <CostSheet
          batch={selected}
          close={() => choose(undefined)}
          save={async (f) => {
            await api("production/" + selected.id + "/costs", {
              version: selected.version,
              labour: paise(String(f.get("labour"))),
              overhead: paise(String(f.get("overhead"))),
              note: String(f.get("note")).trim(),
            });
            choose(undefined);
            note(selected.id + " · Batch costs saved");
            await reload();
          }}
        />
      )}
    </div>
  );
}

type Action = { op: "void" | "credit" | "reverse-credit"; item: Returned };
const operations = {
  void: "Void return",
  credit: "Post credit",
  "reverse-credit": "Reverse credit",
};

export function Returns({ data, reload }: Props) {
  const { result: r, pending } = useReport<Book>("returns", data);
  const [action, setAction] = useState<Action>(),
    [index, pick] = useState<number>(),
    [units, setUnits] = useState("1"),
    [query, setQuery] = useState(""),
    [message, note] = useState("");
  const can = (p: string) => data.user.permissions.includes(p),
    finance = can("finance");
  if (!r) return pending;
  const open = r.lots.filter((l) => l.limit > 0);
  const lot = index === undefined ? undefined : open[index];
  const active = r.items.filter((t) => !t.voided_at);
  const waiting = active.filter((t) => !t.credit);
  const shown = r.items.filter((t) =>
    contains(
      query,
      t.id,
      t.supplier,
      t.sku,
      t.receipt_id,
      t.order_id,
      t.credit || "",
    ),
  );
  function close() {
    pick(undefined);
    setAction(undefined);
    setUnits("1");
  }
  async function transact(path: string, doc: unknown, text: string) {
    await api(path, doc);
    close();
    setQuery("");
    note(text);
    await reload();
  }
  return (
    <div className="stack register">
      {message && (
        <div className="op-message" aria-live="polite">
          {message}
        </div>
      )}
      <Summary
        values={[
          ["Returns", num(active.length), "Excludes voided records"],
          [
            "Units returned",
            num(active.reduce((n, v) => n + v.units, 0)),
            "Removed from stock",
          ],
          finance
            ? [
                "Awaiting credit",
                money(waiting.reduce((n, v) => n + v.amount, 0)),
                waiting.length + " open returns",
              ]
            : ["Available lots", num(open.length), "With unreserved stock"],
        ]}
      />
      <section className="panel">
        <div className="toolbar">
          <Filter
            query={query}
            set={setQuery}
            hint="Search returns, suppliers or SKUs"
          />
          {can("receive") && (
            <button
              className="primary"
              disabled={!open.length}
              onClick={() => pick(0)}
            >
              <Plus />
              New return
            </button>
          )}
        </div>
        {can("receive") && !open.length && (
          <p className="padded">No receipt has unreserved stock available.</p>
        )}
        {shown.map((t) => (
          <div key={t.id} className="reg-batch">
            <div className="reg-head">
              <div>
                <strong>{t.supplier}</strong>
                <small>
                  {t.id} · {t.order_id}
                </small>
              </div>
              <div>
                <b>
                  {num(t.units)} × {t.sku}
                </b>
                <small>{t.receipt_id}</small>
              </div>
              {finance && (
                <div>
                  <b>{money(t.amount)}</b>
                  <small>{t.credit || t.invoice || "No posted invoice"}</small>
                </div>
              )}
              <span
                className={
                  "tag " +
                  (t.voided_at
                    ? "Awaiting"
                    : !finance || t.credit
                      ? "Approved"
                      : "On")
                }
              >
                {t.voided_at
                  ? "Voided"
                  : !finance
                    ? "Returned"
                    : t.credit
                      ? "Credited"
                      : t.invoice
                        ? "Awaiting credit"
                        : "Awaiting posting"}
              </span>
              {!t.voided_at && (
                <div className="actions">
                  {finance && t.invoice && (
                    <button
                      onClick={() =>
                        setAction({
                          op: t.credit ? "reverse-credit" : "credit",
                          item: t,
                        })
                      }
                    >
                      {t.credit ? "Reverse credit" : "Post credit"}
                    </button>
                  )}
                  {can("manage") && !t.credit && (
                    <button onClick={() => setAction({ op: "void", item: t })}>
                      Void return
                    </button>
                  )}
                </div>
              )}
            </div>
            <details>
              <summary>Return history</summary>
              <p>
                {t.reason} · {t.login} · {day(t.stamp)}
              </p>
              {t.history?.map((c) => (
                <p key={c.id}>
                  {c.id} · {day(c.stamp)} · {c.login}
                  {c.reversed_at && (
                    <small>
                      Reversed {day(c.reversed_at)} · {c.reason}
                    </small>
                  )}
                </p>
              ))}
              {t.voided_at && (
                <p>
                  Voided {day(t.voided_at)} · {t.void_reason}
                </p>
              )}
            </details>
          </div>
        ))}
        {!shown.length && (
          <div className="empty">
            <RotateCcw />
            <p>
              {query
                ? "No matching returns."
                : "No supplier returns have been recorded."}
            </p>
          </div>
        )}
      </section>
      <small>
        Returns reduce stock immediately. They preserve the original receipt and
        delivery date.{" "}
        {finance &&
          "Post the matching purchase invoice before entering a supplier credit."}
      </small>
      {lot && (
        <Sheet
          title="New supplier return"
          submit="Record return"
          close={close}
          save={async (f) => {
            const id = orderKey(String(f.get("id")));
            await transact(
              "returns",
              {
                id,
                receipt_id: lot.receipt_id,
                sku: lot.sku,
                units: Number(units),
                reason: String(f.get("reason")).trim(),
              },
              id + " · Return recorded",
            );
          }}
        >
          <label>
            Receipt lot
            <select
              value={index}
              onChange={(e) => {
                pick(+e.target.value);
                setUnits("1");
              }}
            >
              {open.map((l, i) => (
                <option key={l.receipt_id + ":" + l.sku} value={i}>
                  {l.receipt_id} · {l.sku} · {l.supplier}
                </option>
              ))}
            </select>
          </label>
          <div className="fields">
            <label>
              Return number
              <input name="id" {...docField} placeholder="RT-1001" />
            </label>
            <label>
              Units to return
              <input
                type="number"
                min={1}
                max={lot.limit}
                step={1}
                required
                value={units}
                onChange={(e) => setUnits(e.target.value)}
              />
            </label>
          </div>
          <label>
            Reason for return
            <input
              name="reason"
              maxLength={80}
              required
              placeholder="Describe the reason"
            />
          </label>
          <div className="ledger">
            <div>
              Available from this lot<b>{num(lot.limit)} units</b>
            </div>
            {finance && (
              <div>
                Expected supplier credit
                <b>{money(lot.price * Number(units))}</b>
              </div>
            )}
          </div>
          <small>
            Record only goods already sent back. This action removes stock. It
            does not create a replacement delivery or post a credit.
          </small>
        </Sheet>
      )}
      {action && (
        <Sheet
          title={operations[action.op] + " · " + action.item.id}
          submit={"Confirm " + action.op.replace("-", " ")}
          close={close}
          save={async (f) => {
            const t = action.item,
              reason = String(f.get("reason") || "").trim();
            const payload =
              action.op === "credit"
                ? {
                    id: orderKey(String(f.get("id"))),
                    amount: paise(String(f.get("amount"))),
                  }
                : action.op === "void"
                  ? { reason }
                  : { reason, credit: t.credit };
            await transact(
              "returns/" + t.id + "/" + action.op,
              payload,
              t.id +
                " · " +
                {
                  credit: "Credit posted",
                  "reverse-credit": "Credit reversed",
                  void: "Stock restored",
                }[action.op],
            );
          }}
        >
          <div>
            <strong>
              {action.item.supplier} · {action.item.order_id}
            </strong>
            <p>
              {action.item.units} × {action.item.sku} ·{" "}
              {money(action.item.amount)}
            </p>
          </div>
          {action.op === "credit" ? (
            <>
              <div className="fields">
                <label>
                  Credit note number
                  <input name="id" {...docField} placeholder="CN-1001" />
                </label>
                <label>
                  Credit amount (₹)
                  <input
                    type="number"
                    min="0.01"
                    step="0.01"
                    name="amount"
                    required
                    defaultValue={action.item.amount / 100}
                  />
                </label>
              </div>
              <small>
                Check the supplier note against {action.item.invoice}. Posting
                debits accounts payable and credits inventory. Only full credits
                are supported.
              </small>
            </>
          ) : (
            <>
              <p>
                {action.op === "void"
                  ? "This will restore stock to receipt " +
                    action.item.receipt_id +
                    "."
                  : "This will reverse " +
                    action.item.credit +
                    " in the purchase journal and keep the goods returned."}
              </p>
              <label>
                Correction reason
                <input required name="reason" maxLength={80} />
              </label>
            </>
          )}
        </Sheet>
      )}
    </div>
  );
}

export function Reconciliation({
  data,
  inspect,
  go,
}: {
  data: Workspace;
  inspect: (id: string) => void;
  go: (i: number) => void;
}) {
  const { result: r, pending } = useReport<Comparison>("reconciliation", data);
  const [only, toggle] = useState(true),
    [query, set] = useState("");
  if (!r) return pending;
  const rows = r.lines.filter(
    (l) =>
      (!only || l.issues.length || l.gap) &&
      contains(query, l.id, l.invoice || "", l.supplier),
  );
  const values: [string, number][] = [
    ["Stock corrections", r.adjustments],
    ["Parts on hand", r.components],
    ["Materials used in production", r.materials],
    ["Unexplained difference", r.physical_gap],
  ];
  return (
    <div className="stack register">
      <Summary
        values={[
          [
            "Net receipts",
            money(r.expected),
            "Deliveries less physical returns",
          ],
          [
            "Posted purchases",
            money(r.posted),
            "Invoices less credits and reversals",
          ],
          [
            "Net difference",
            money(r.gap),
            num(r.unmatched) + " orders to review",
          ],
        ]}
      />
      <section className="panel padded">
        <div className="split">
          <h2>Material balance</h2>
          <span className={"tag " + (r.physical_gap ? "On" : "Approved")}>
            {!r.physical_gap && <CircleCheck />}
            {r.physical_gap ? "Check stock" : "Stock accounted for"}
          </span>
        </div>
        <div className="reg-cost">
          {values.map(([k, v]) => (
            <div key={k}>
              <small>{k}</small>
              <strong>{money(v)}</strong>
            </div>
          ))}
        </div>
        <small>
          Opening components of {money(r.opening)} and signed stock corrections are added to net receipts. Labour and overhead of {money(r.conversion)} are excluded from this
          comparison.
        </small>
      </section>
      <section className="panel">
        <div className="toolbar">
          <Filter query={query} set={set} hint="Search orders or invoices" />
          <button aria-pressed={only} onClick={() => toggle(!only)}>
            {only && <Check />}Needs review
          </button>
        </div>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {[
                  "Purchase order",
                  "Net receipts",
                  "Posted",
                  "Difference",
                  "Review",
                ].map((t) => (
                  <th key={t}>{t}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((l) => (
                <tr key={l.id}>
                  <td>
                    <button className="link" onClick={() => inspect(l.id)}>
                      {l.id}
                    </button>
                    <small>
                      {l.supplier} · {l.invoice || "No invoice"}
                    </small>
                  </td>
                  <td>
                    {money(l.net)}
                    {l.returned > 0 && (
                      <small>Returned {money(l.returned)}</small>
                    )}
                  </td>
                  <td>{money(l.posted)}</td>
                  <td className={l.gap ? "red" : ""}>{money(l.gap)}</td>
                  <td>
                    {l.issues.length
                      ? l.issues.map((i) => <small key={i}>{i}</small>)
                      : l.gap
                        ? "Review difference"
                        : l.received
                          ? "Matched"
                          : "No activity"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!rows.length && (
          <div className="empty">
            {only && !query && !r.unmatched
              ? "No orders need review."
              : "No matching orders."}
          </div>
        )}
        <div className="foot">
          Absolute differences · {money(r.absolute_gap)}
          <span>Pending supplier credits · {money(r.pending_credit)}</span>
        </div>
      </section>
      <div className="actions">
        <button onClick={() => go(5)}>
          Open purchase journal <ArrowRight />
        </button>
        <button onClick={() => go(11)}>
          View returns <ArrowRight />
        </button>
      </div>
    </div>
  );
}
