import { useState, type FormEvent } from "react";
import { Plus, Trash2 } from "lucide-react";
import { type Order, type Workspace, money, orderKey } from "./data";

type Submit = (path: string, body: unknown) => Promise<void>;
const codePattern = "[a-zA-Z0-9][a-zA-Z0-9_.\\-]*";
const idField = {
  required: true,
  maxLength: 32,
  pattern: codePattern,
  title: "Letters, digits, dots, dashes and underscores",
};
const qty = { type: "number", min: 1, max: 1000000, step: 1, required: true };
const cost = {
  type: "number",
  min: 0.01,
  max: 1000000,
  step: 0.01,
  required: true,
};
const paise = (v: string) => Math.round(Number(v) * 100);
let counter = 0;
function blank() {
  return { key: ++counter, sku: "", name: "", units: "1", price: "" };
}
export function NewDocument({
  data,
  design,
  save,
}: {
  data: Workspace;
  design: boolean;
  save: Submit;
}) {
  const [rows, setRows] = useState([blank()]);
  function patch(key: number, change: Partial<ReturnType<typeof blank>>) {
    setRows(rows.map((r) => (r.key === key ? { ...r, ...change } : r)));
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const lines = rows.map((r) => ({
      sku: orderKey(r.sku),
      units: Number(r.units),
      ...(!design ? { name: r.name, price: paise(r.price) } : {}),
    }));
    void save(design ? "designs" : "orders", {
      id: orderKey(String(fd.get("id"))),
      lines,
      ...(design
        ? { model: fd.get("model") }
        : { supplier: fd.get("supplier"), due: fd.get("due") }),
    });
  }
  return (
    <form onSubmit={submit}>
      <div className="fields">
        <label>
          {design ? "Model name" : "Supplier"}
          <input
            required
            maxLength={80}
            name={design ? "model" : "supplier"}
            list={design ? "models" : "suppliers"}
            placeholder={design ? "Aero task chair" : "Supplier name"}
          />
        </label>
        <label>
          {design ? "Revision" : "Order number"}
          <input
            {...idField}
            name="id"
            placeholder={design ? "B" : "PO-1042"}
          />
        </label>
        {!design && (
          <label>
            Delivery due
            <input type="date" name="due" required />
          </label>
        )}
      </div>
      <datalist id="models">
        {Array.from(
          new Set([
            ...data.designs.map((d) => d.model),
            ...data.products
              .filter((p) => p.kind === "Finished")
              .map((p) => p.name),
          ]),
        ).map((m) => (
          <option key={m}>{m}</option>
        ))}
      </datalist>
      <datalist id="suppliers">
        {Array.from(
          new Set([
            ...data.orders.map((o) => o.supplier),
            ...data.contacts
              .filter((p) => p.kind === "Supplier")
              .map((p) => p.name),
          ]),
        ).map((m) => (
          <option key={m}>{m}</option>
        ))}
      </datalist>
      <datalist id="skus">
        {data.stock.map((p) => (
          <option key={p.sku} value={p.sku}>
            {p.name}
          </option>
        ))}
      </datalist>
      <h3>{design ? "Components per finished unit" : "Order lines"}</h3>
      {rows.map((r, i) => (
        <div className="line" key={r.key}>
          <div className="linehead">
            Item {i + 1}
            {rows.length > 1 && (
              <button
                type="button"
                aria-label={"Remove item " + (i + 1)}
                className="icon"
                onClick={() => setRows(rows.filter((a) => a.key !== r.key))}
              >
                <Trash2 />
              </button>
            )}
          </div>
          <div className="fields">
            <label>
              SKU
              {design ? (
                <select
                  value={r.sku}
                  required
                  onChange={(e) => patch(r.key, { sku: e.target.value })}
                >
                  <option value="">Choose a part</option>
                  {data.stock.map((p) => (
                    <option key={p.sku} value={p.sku}>
                      {p.name} · {p.sku}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  {...idField}
                  list="skus"
                  value={r.sku}
                  onChange={(e) => {
                    const sku = orderKey(e.target.value),
                      p = data.stock.find((x) => x.sku === sku);
                    patch(r.key, {
                      sku,
                      ...(p
                        ? {
                            name: p.name,
                            price: p.price ? String(p.price / 100) : "",
                          }
                        : {}),
                    });
                  }}
                />
              )}
            </label>
            {!design && (
              <label>
                Item name
                <input
                  required
                  maxLength={80}
                  value={r.name}
                  onChange={(e) => patch(r.key, { name: e.target.value })}
                />
              </label>
            )}
            <label>
              Quantity
              <input
                {...qty}
                value={r.units}
                onChange={(e) => patch(r.key, { units: e.target.value })}
              />
            </label>
            {!design && (
              <label>
                Unit price (₹)
                <input
                  {...cost}
                  value={r.price}
                  onChange={(e) => patch(r.key, { price: e.target.value })}
                />
              </label>
            )}
          </div>
        </div>
      ))}
      <button
        className="subtle"
        type="button"
        disabled={rows.length >= 50}
        onClick={() => setRows([...rows, blank()])}
      >
        <Plus /> Add component
      </button>
      <footer>
        {!design && (
          <strong>
            {money(
              rows.reduce((s, r) => s + Number(r.units) * paise(r.price), 0),
            )}
          </strong>
        )}
        <button className="primary">
          {design ? "Save revision" : "Create order"}
        </button>
      </footer>
    </form>
  );
}

export function RecordForm({
  order,
  today,
  bill,
  save,
}: {
  order: Order;
  today: string;
  bill: boolean;
  save: Submit;
}) {
  const lines = order.lines.filter((l) => bill || l.units > l.received);
  const [notice, setNotice] = useState("");
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const parts = lines
      .map((l, i) => ({
        sku: l.sku,
        units: Number(f.get("qty" + i)),
        ...(bill ? { price: paise(String(f.get("price" + i))) } : {}),
      }))
      .filter((l) => l.units > 0);
    if (!parts.length) return setNotice("Enter at least one received unit.");
    setNotice("");
    void save("orders/" + order.id + (bill ? "/invoices" : "/receipts"), {
      id: orderKey(String(f.get("id"))),
      ...(!bill && f.get("delivered_on")
        ? { delivered_on: String(f.get("delivered_on")) }
        : {}),
      lines: parts,
    });
  }
  return (
    <form onSubmit={submit}>
      <p>
        {order.supplier} · {order.id}
      </p>
      <label>
        {bill ? "Final invoice number" : "Goods receipt number"}
        <input name="id" {...idField} placeholder={bill ? "INV-…" : "GRN-…"} />
      </label>
      {!bill && (
        <label style={{ marginTop: 12 }}>
          Actual delivery date (IST)
          <input
            name="delivered_on"
            type="date"
            defaultValue={today}
            max={today}
            required
          />
        </label>
      )}
      <p className="hint">
        {bill
          ? "Check every price and quantity against the supplier’s invoice. Only one final invoice is supported."
          : "Record only the units in this delivery. Use zero for omitted items."}
      </p>
      {lines.map((l, i) => (
        <div key={l.sku} className="line">
          <strong>
            {l.name} · {l.sku}
          </strong>
          <div className="fields">
            <label>
              {bill
                ? "Billed units"
                : "Received now · " + (l.units - l.received) + " open"}
              <input
                {...qty}
                name={"qty" + i}
                min={bill ? 1 : 0}
                max={bill ? 1000000 : l.units - l.received}
                defaultValue={bill ? l.units : 0}
              />
            </label>
            {bill && (
              <label>
                Unit price (₹)
                <input
                  {...cost}
                  name={"price" + i}
                  defaultValue={l.price / 100}
                />
              </label>
            )}
          </div>
        </div>
      ))}
      {notice && <p role="alert">{notice}</p>}
      <footer>
        <button className="primary">
          {bill ? "Save invoice" : "Save receipt"}
        </button>
      </footer>
    </form>
  );
}
