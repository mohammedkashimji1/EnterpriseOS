import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import {
  Check,
  Plus,
  Search,
  Upload,
  Download,
  ArrowRight,
} from "lucide-react";
import {
  api,
  day,
  money,
  num,
  orderKey,
  type Product,
  type Sale,
  type Workspace,
} from "./data";
import { Dialog } from "./dialog";
import { isLow } from "./overview";
export { Overview } from "./overview";

type Props = { data: Workspace; reload: () => Promise<void> };
type Editor = {
  title: string;
  path: string;
  message: string;
  body: ReactNode;
  payload: (f: FormData) => unknown;
};
const numberField = {
  type: "number",
  step: 1,
  min: 0,
  max: 1000000,
  required: true,
};
const code = {
  required: true,
  maxLength: 32,
  pattern: "[a-zA-Z0-9][a-zA-Z0-9_.\\-]*",
  title: "Use letters, digits, dots, dashes or underscores.",
};
const str = (f: FormData, k: string) => String(f.get(k) ?? "").trim();
const paise = (f: FormData, k: string) => Math.round(Number(str(f, k)) * 100);

function useEditor(reload: Props["reload"]) {
  const [edit, set] = useState<Editor>(),
    [busy, wait] = useState(false),
    [error, fail] = useState(""),
    [notice, say] = useState("");
  function open(editor: Editor) {
    fail("");
    say("");
    set(editor);
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!edit || busy) return;
    wait(true);
    fail("");
    try {
      await api(edit.path, edit.payload(new FormData(e.currentTarget)));
      set(undefined);
      say(edit.message);
      await reload();
    } catch (err) {
      fail(err instanceof Error ? err.message : "Unable to save.");
    } finally {
      wait(false);
    }
  }
  const dialog = edit ? (
    <Dialog
      title={edit.title}
      close={() => {
        if (!busy) set(undefined);
      }}
    >
      <form onSubmit={submit}>
        <fieldset disabled={busy} className="stack commerce">
          {edit.body}
          {error && <p role="alert">{error}</p>}
          {busy && <small>Saving…</small>}
        </fieldset>
      </form>
    </Dialog>
  ) : null;
  return {
    open,
    dialog,
    notice: notice ? (
      <div className="op-message" aria-live="polite">
        <Check />
        {notice}
      </div>
    ) : null,
  };
}

function SearchBox({
  value,
  set,
  hint,
}: {
  value: string;
  set: (s: string) => void;
  hint: string;
}) {
  return (
    <label className="search">
      <Search />
      <input
        type="search"
        value={value}
        placeholder={hint}
        aria-label={hint}
        onChange={(e) => set(e.target.value)}
      />
    </label>
  );
}
const matches = (q: string, ...values: string[]) =>
  values.join(" ").toLowerCase().includes(q.trim().toLowerCase());

function EditorFields({ data, item }: { data: Workspace; item?: Product }) {
  const [kind, pick] = useState(item?.kind ?? "Finished"),
    [opening, set] = useState(String(item?.opening ?? 0));
  const finished = kind === "Finished";
  const models = [...new Set(data.designs.map((d) => d.model))];
  return (
    <>
      <div className="fields">
        <label>
          Product type
          <select
            name="kind"
            value={kind}
            disabled={!!item}
            onChange={(e) => pick(e.target.value as Product["kind"])}
          >
            <option value="Finished">Finished product</option>
            <option value="Component">Component</option>
          </select>
        </label>
        <label>
          SKU
          <input
            name="sku"
            {...code}
            readOnly={!!item}
            defaultValue={item?.sku}
            placeholder={finished ? "CHAIR-01" : "FRAME-01"}
          />
        </label>
        <label>
          Product name
          <input
            name="name"
            required
            maxLength={80}
            readOnly={!!item}
            list={finished ? "model-names" : undefined}
            defaultValue={item?.name}
            placeholder={
              finished ? "Choose a model or enter a name" : "Component name"
            }
          />
        </label>
        <datalist id="model-names">
          {models.map((m) => (
            <option key={m} value={m} />
          ))}
        </datalist>
        <label>
          Unit of measure
          <input
            required
            maxLength={16}
            readOnly={!!item}
            name="unit"
            defaultValue={item?.unit ?? "pcs"}
          />
        </label>
        <label>
          Category
          <input
            maxLength={60}
            name="category"
            defaultValue={item?.category}
            placeholder="Optional"
          />
        </label>
        <label>
          Minimum stock
          <input
            name="minimum"
            {...numberField}
            defaultValue={item?.minimum ?? 0}
          />
        </label>
        <label>
          Opening quantity
          <input
            name="opening"
            {...numberField}
            readOnly={!!item}
            value={opening}
            onChange={(e) => set(e.target.value)}
          />
        </label>
        {finished ? (
          <label key="sell">
            Selling price per unit (₹)
            <input
              name="price"
              {...numberField}
              min=".01"
              step=".01"
              defaultValue={item?.price ? item.price / 100 : ""}
            />
          </label>
        ) : +opening > 0 ? (
          <label key="cost">
            Opening cost per unit (₹)
            <input
              name="opening_cost"
              readOnly={!!item}
              {...numberField}
              min=".01"
              step=".01"
              defaultValue={item?.opening_cost ? item.opening_cost / 100 : ""}
            />
          </label>
        ) : null}
      </div>
      <label>
        Description
        <textarea
          name="description"
          defaultValue={item?.description}
          maxLength={400}
          rows={2}
          placeholder="Size, colour, material or specifications"
        />
      </label>
      <small>
        {item
          ? "The SKU, name, unit and opening figures are fixed to preserve stock history."
          : "Enter stock you already hold. Opening figures cannot be edited after saving. A minimum of zero turns alerts off."}{" "}
        {finished
          ? "Use the exact design model name to include production from all revisions."
          : "Opening components are used before purchase receipts."}
      </small>
      <footer>
        <button className="primary">
          {item ? "Save changes" : "Save product"}
        </button>
      </footer>
    </>
  );
}

function productEditor(data: Workspace, item?: Product): Editor {
  return {
    title: item ? "Edit " + item.sku : "Add product",
    path: "products",
    message: item ? "Product updated" : "Product added",
    body: <EditorFields data={data} item={item} />,
    payload: (f) => ({
      sku: orderKey(str(f, "sku")),
      kind: item?.kind ?? str(f, "kind"),
      name: str(f, "name"),
      unit: str(f, "unit"),
      category: str(f, "category"),
      description: str(f, "description"),
      minimum: +str(f, "minimum"),
      opening: +str(f, "opening"),
      opening_cost: paise(f, "opening_cost"),
      price: paise(f, "price"),
      version: item?.version ?? 0,
    }),
  };
}

const header =
  "sku,name,kind,unit,category,description,opening,opening_cost_inr,price_inr,minimum";
type Preview = { count: number; components: number; sample: Product[] };
function ImportFields() {
  const [preview, set] = useState<Preview>(),
    [error, fail] = useState(""),
    [content, save] = useState(""),
    [busy, wait] = useState(false);
  async function choose(file?: File) {
    fail("");
    set(undefined);
    save("");
    if (!file) return;
    wait(true);
    try {
      if (file.size > 500000)
        throw new Error("Choose a file smaller than 500 KB.");
      const csv = await file.text();
      set(
        await api<Preview>("products/import", { content: csv, preview: true }),
      );
      save(csv);
    } catch (e) {
      fail(e instanceof Error ? e.message : "Could not read the CSV.");
    } finally {
      wait(false);
    }
  }
  return (
    <>
      <a
        className="template"
        href={
          "data:text/csv;charset=utf-8," + encodeURIComponent(header + "\r\n")
        }
        download="enterpriseos-products.csv"
      >
        <Download />
        Download blank CSV template
      </a>
      <small>
        Use Finished with a selling price, or Component with an opening unit
        cost if you have stock. Use whole quantities and INR without currency
        symbols. Leave unused amounts blank. Up to 500 new SKUs per file.
      </small>
      <label>
        CSV file
        <input
          type="file"
          accept=".csv,text/csv"
          disabled={busy}
          onChange={(e) => void choose(e.target.files?.[0])}
        />
      </label>
      <input type="hidden" name="csv" value={content} />
      {busy && <p>Checking rows…</p>}
      {error && <p role="alert">{error}</p>}
      {preview && (
        <>
          <div>
            <strong>{num(preview.count)} new products</strong>
            <small>
              {preview.components} components ·{" "}
              {preview.count - preview.components} finished products · first{" "}
              {preview.sample.length} shown
            </small>
          </div>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>SKU</th>
                  <th>Name</th>
                  <th>Opening</th>
                  <th>Unit cost / price</th>
                </tr>
              </thead>
              <tbody>
                {preview.sample.map((p) => (
                  <tr key={p.sku}>
                    <td>{p.sku}</td>
                    <td>{p.name}</td>
                    <td>
                      {p.opening} {p.unit}
                    </td>
                    <td>{money(p.price || p.opening_cost || 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <small>
            Check opening figures before saving. Existing products will never be
            overwritten.
          </small>
        </>
      )}
      <footer>
        <button disabled={!preview || busy} className="primary">
          Import products
        </button>
      </footer>
    </>
  );
}

type CountEntry = {
  id: string;
  previous_qty: number;
  counted: number;
  creator: string;
  stamp: string;
  reason: string;
  value_change: number;
  lots: {origin: string; lot: string; units: number; price: number}[];
};
function CountFields({item}: {item: Product}) {
  const [qty, set] = useState(String(item.on_hand));
  const [history, saved] = useState<CountEntry[]>();
  const [problem, fail] = useState(false);
  const change = Number(qty) - item.on_hand;
  useEffect(() => {
    let active = true;
    api<CountEntry[]>("counts?sku=" + encodeURIComponent(item.sku))
      .then(list => {if (active) saved(list);})
      .catch(() => {if (active) fail(true);});
    return () => {active=false;};
  }, [item.sku]);
  return <>
    <div>
      <h2>{item.name}</h2>
      <p>{num(item.on_hand)} {item.unit} on hand · {num(item.booked)} reserved</p>
    </div>
    <div className="fields">
      <label>
        Count reference
        <input name="id" placeholder="SC-001" {...code} />
      </label>
      <label>
        Physical quantity
        <input name="counted" {...numberField} min={Math.max(item.booked,item.on_hand-1000000)}
          max={item.on_hand+1000000} value={qty} onChange={e=>set(e.target.value)} />
      </label>
    </div>
    {item.kind==="Component" && change>0 &&
      <label>Cost per additional unit (₹)
        <input name="unit_cost" type="number" min="0.01" max="1000000" step="0.01" required />
      </label>}
    <label>
      Reason for correction
      <input name="reason" placeholder="Explain the difference" maxLength={80} required />
    </label>
    <div className="ledger" aria-live="polite">
      <div>Change in stock <b>{change>0?"+":""}{num(change)} {item.unit}</b></div>
      <div>Available after count <b>{num(Number(qty)-item.booked)} {item.unit}</b></div>
    </div>
    {Number(qty)<item.booked ? <p role="alert">Resolve reservations before entering a lower quantity.</p>
      : <small>Include reserved units in the count. Corrections stay in history and do not create invoices.{item.kind==="Component" && change<0 ? " Removed units use the oldest available lots first." : ""}</small>}
    <footer><button className="primary" disabled={!qty || !change || Number(qty)<item.booked}>Save correction</button></footer>
    <section className="count-log">
      <h2>Count history</h2>
      {problem ? <p role="alert">Unable to load count history. Reopen this form to retry.</p>
        : !history ? <small>Loading history…</small>
        : !history.length ? <small>No corrections recorded.</small> : history.map(row=>
          <div key={row.id}>
            <strong>{row.id} · {num(row.previous_qty)} → {num(row.counted)} {item.unit}</strong>
            <p>{row.reason}</p>
            <small>@{row.creator} · {day(row.stamp)}{item.kind==="Component" && " · " + money(row.value_change)}</small>
            {row.lots.map(l=><small key={l.origin+l.lot}>{l.origin} {l.lot} · {num(l.units)} × {money(l.price)}</small>)}
          </div>)}
    </section>
  </>;
}

function countEditor(item:Product):Editor {
  return {
    title:"Physical count · " + item.sku,
    message:"Stock corrected · " + item.sku,
    path:"counts",
    body:<CountFields item={item}/>,
    payload:f=>({
      sku:item.sku, previous:item.on_hand, id:orderKey(str(f,"id")),
      counted:Number(str(f,"counted")),reason:str(f,"reason"),unit_cost:paise(f,"unit_cost")
    })
  };
}

export function Products({ data, reload }: Props) {
  const { open, dialog, notice } = useEditor(reload);
  const [q, set] = useState(""),
    [filter, choose] = useState("All products");
  const edit = data.user.permissions.includes("catalog");
  const rows = data.products.filter(
    (p) =>
      (filter === "All products" ||
        filter === p.kind ||
        (filter === "Low stock" && isLow(p))) &&
      matches(q, p.sku, p.name, p.category, p.description),
  );
  const prices = data.user.permissions.some((s) =>
    ["finance", "sell"].includes(s),
  );
  return (
    <div className="stack commerce">
      {notice}
      <section className="panel">
        <div className="toolbar">
          <SearchBox value={q} set={set} hint="Search products or SKUs" />
          <select
            aria-label="Product filter"
            value={filter}
            onChange={(e) => choose(e.target.value)}
          >
            <option>All products</option>
            <option value="Finished">Finished products</option>
            {data.user.role !== "sales" && (
              <option value="Component">Components</option>
            )}
            <option>Low stock</option>
          </select>
          {edit && (
            <div className="actions">
              <button
                onClick={() =>
                  open({
                    title: "Import products",
                    path: "products/import",
                    message: "Products imported",
                    body: <ImportFields />,
                    payload: (f) => ({ content: f.get("csv"), preview: false }),
                  })
                }
              >
                <Upload /> Import CSV
              </button>
              <button
                className="primary"
                onClick={() => open(productEditor(data))}
              >
                <Plus /> Add product
              </button>
            </div>
          )}
        </div>
        {rows.length ? (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Product / SKU</th>
                  <th>Type</th>
                  <th>On hand</th>
                  <th>Reserved</th>
                  <th>Available</th>
                  {prices && <th>Sale price</th>}
                  {edit && <th>Action</th>}
                </tr>
              </thead>
              <tbody>
                {rows.map((p) => (
                  <tr key={p.sku}>
                    <td className="wrap">
                      <strong>{p.name}</strong>
                      <small>
                        {p.sku}
                        {p.category && " · " + p.category}
                      </small>
                      <details>
                        <summary>Details</summary>
                        <small>{p.description || "No description"}</small>
                        <small>
                          Opening {num(p.opening)} {p.unit}
                          {p.opening_cost ? " at " + money(p.opening_cost) : ""}
                        </small>
                        {!!p.adjustment && <small>Net corrections {num(p.adjustment)} {p.unit}</small>}
                        {p.kind === "Finished" && (
                          <small>
                            Built {num(p.built ?? 0)} · Dispatched{" "}
                            {num(p.dispatched ?? 0)}
                          </small>
                        )}
                      </details>
                    </td>
                    <td>{p.kind}</td>
                    <td>{num(p.on_hand)}</td>
                    <td>{num(p.booked)}</td>
                    <td>
                      <strong>
                        {num(p.available)} {p.unit}
                      </strong>
                      {p.minimum > 0 && (
                        <small className={isLow(p) ? "red" : ""}>
                          {isLow(p) ? "Low · " : ""}Min {num(p.minimum)}
                        </small>
                      )}
                    </td>
                    {prices && <td>{p.price ? money(p.price) : "—"}</td>}
                    {edit && (
                      <td>
                        <div className="actions">
                          <button onClick={() => open(productEditor(data, p))}>Edit</button>
                          <button onClick={() => open(countEditor(p))}>Count stock</button>
                        </div>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty">
            {data.products.length
              ? "No matching products."
              : edit
                ? "Add your first product or import a CSV to get started."
                : "No products are listed for your role yet."}
          </div>
        )}
        <div className="foot">
          {rows.length} of {data.products.length} products
          <span>Available stock excludes reservations.</span>
        </div>
      </section>
      {dialog}
    </div>
  );
}

function SaleFields({
  products,
  data,
}: {
  products: Product[];
  data: Workspace;
}) {
  const [sku, pick] = useState(
      products.find((p) => p.available > 0)?.sku || "",
    ),
    [units, set] = useState("1");
  const item = products.find((p) => p.sku === sku);
  return (
    <>
      <div className="fields">
        <label>
          Sales order number
          <input {...code} name="id" placeholder="SO-1001" />
        </label>
        <label>
          Customer name
          <input name="customer" list="buyers" required maxLength={80} />
          <datalist id="buyers">
            {data.contacts
              .filter((c) => c.kind === "Customer")
              .map((c) => (
                <option key={c.name} value={c.name} />
              ))}
          </datalist>
        </label>
      </div>
      <label>
        Finished product
        <select
          name="sku"
          required
          value={sku}
          onChange={(e) => pick(e.target.value)}
        >
          {products.map((p) => (
            <option key={p.sku} disabled={!p.available} value={p.sku}>
              {p.name} · {p.sku} · {num(p.available)} {p.unit} available
            </option>
          ))}
        </select>
      </label>
      <label>
        Order quantity
        <input
          {...numberField}
          name="units"
          min={1}
          max={Math.min(1000000, item?.available ?? 0)}
          value={units}
          onChange={(e) => set(e.target.value)}
        />
      </label>
      <input type="hidden" name="price" value={item?.price ?? 0} />
      <div className="ledger">
        <div>
          Price per unit<b>{money(item?.price ?? 0)}</b>
        </div>
        <div>
          Order value before tax
          <b>{money((item?.price ?? 0) * Number(units))}</b>
        </div>
      </div>
      <small>
        Booking reserves these units immediately. Stock leaves the company when
        dispatch is confirmed.
      </small>
      <footer>
        <button className="primary">Book order</button>
      </footer>
    </>
  );
}

function closeOrder(o: Sale, dispatch: boolean): Editor {
  const action = dispatch ? "dispatch" : "cancel";
  return {
    title: (dispatch ? "Dispatch " : "Cancel ") + o.id,
    path: "sales/" + o.id + "/" + action,
    message: o.id + (dispatch ? " dispatched" : " cancelled"),
    payload: (f) => (dispatch ? {} : { reason: str(f, "reason") }),
    body: (
      <>
        <div>
          <h2>{o.customer}</h2>
          <p>
            {o.id} · {num(o.units)} × {o.sku}
          </p>
        </div>
        {dispatch ? (
          <p>
            Confirm only after shipment. This permanently deducts the reserved
            units from stock.
          </p>
        ) : (
          <label>
            Cancellation reason
            <input required maxLength={80} name="reason" />
            <small>The units will become available again.</small>
          </label>
        )}
        <footer>
          <button className="primary">
            {dispatch ? "Confirm dispatch" : "Confirm cancellation"}
          </button>
        </footer>
      </>
    ),
  };
}

export function Sales({
  data,
  reload,
  go,
}: Props & { go: (view: number) => void }) {
  const { open, dialog, notice } = useEditor(reload);
  const [q, set] = useState(""),
    [state, filter] = useState("All orders");
  const products = data.products.filter((p) => p.kind === "Finished");
  const can = (s: string) => data.user.permissions.includes(s);
  const available = products.some((p) => p.available > 0);
  const rows = data.sales.filter(
    (o) =>
      (state === "All orders" || state === o.state) &&
      matches(q, o.id, o.customer, o.sku, o.creator),
  );
  const prices = can("sell") || can("finance");
  return (
    <div className="stack commerce">
      {notice}
      {can("sell") && !available && (
        <div className="panel padded">
          <h2>No finished stock available</h2>
          <p>
            {can("catalog")
              ? "Add a finished product with opening stock or match its name to a completed production model."
              : "Ask your manager to add stock or complete a build."}
          </p>
          <button className="link" onClick={() => go(14)}>
            View products <ArrowRight />
          </button>
        </div>
      )}
      <section className="panel">
        <div className="toolbar">
          <SearchBox
            value={q}
            set={set}
            hint="Search orders, customers or SKUs"
          />
          <select
            aria-label="Order state"
            value={state}
            onChange={(e) => filter(e.target.value)}
          >
            {["All orders", "Booked", "Dispatched", "Cancelled"].map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
          {can("sell") && (
            <button
              className="primary"
              disabled={!available}
              onClick={() =>
                open({
                  title: "New sales order",
                  path: "sales",
                  message: "Order booked and stock reserved",
                  body: <SaleFields products={products} data={data} />,
                  payload: (f) => ({
                    id: orderKey(str(f, "id")),
                    sku: str(f, "sku"),
                    customer: str(f, "customer"),
                    units: +str(f, "units"),
                    price: +str(f, "price"),
                  }),
                })
              }
            >
              <Plus /> New sales order
            </button>
          )}
        </div>
        {rows.length ? (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Customer</th>
                  <th>Product</th>
                  {prices && <th>Order value</th>}
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((o) => (
                  <tr key={o.id}>
                    <td>
                      {o.id}
                      <small>{day(o.created_at)}</small>
                    </td>
                    <td className="wrap">
                      {o.customer}
                      <small>By {o.creator}</small>
                    </td>
                    <td>
                      {num(o.units)} × {o.sku}
                      <small>
                        {products.find((p) => p.sku === o.sku)?.name}
                      </small>
                    </td>
                    {prices && (
                      <td>
                        {money(o.units * (o.price ?? 0))}
                        <small>{money(o.price ?? 0)} each</small>
                      </td>
                    )}
                    <td className="wrap">
                      <span
                        className={
                          "tag " +
                          (o.state === "Booked"
                            ? "Ready"
                            : o.state === "Dispatched"
                              ? "Approved"
                              : "Awaiting")
                        }
                      >
                        <i />
                        {o.state}
                      </span>
                      <small>{o.note}</small>
                    </td>
                    <td>
                      {o.state === "Booked" ? (
                        <div className="actions">
                          {can("dispatch") && (
                            <button onClick={() => open(closeOrder(o, true))}>
                              Dispatch
                            </button>
                          )}
                          {can("sell") && !o.invoiced && (
                            <button onClick={() => open(closeOrder(o, false))}>
                              Cancel
                            </button>
                          )}
                          {o.invoiced ? (
                            <small>Invoiced</small>
                          ) : (
                            !can("sell") && !can("dispatch") && "—"
                          )}
                        </div>
                      ) : (
                        <small>
                          {o.updated_by} · {day(o.updated_at)}
                        </small>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty">
            {data.sales.length ? "No matching orders." : "No sales orders yet."}
          </div>
        )}
        <div className="foot">
          {rows.length} orders
          <span>
            {prices
              ? "INR · Excludes tax and freight"
              : "Dispatch confirmed shipments only"}
          </span>
        </div>
      </section>
      {dialog}
    </div>
  );
}
