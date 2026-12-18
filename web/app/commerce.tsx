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
  unresolvedDamage,
  type Product,
  type Sale,
  type Workspace,
} from "./data";
import { Dialog } from "./dialog";
import { CatalogueExport } from "./catalogue-export";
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

type Preview = { count: number; components: number; items: Product[]; destination: string };

function ImportFields({ data }: {data: Workspace}) {
  const [preview, set] = useState<Preview>(),
    [error, fail] = useState(""),
    [content, save] = useState(""),
    [source, format] = useState("csv"),
    [q, filter] = useState(""),
    [busy, wait] = useState(false);
  async function choose(file?: File) {
    fail("");
    set(undefined);
    save("");
    filter("");
    if (!file) return;
    wait(true);
    try {
      const kind = /\.(db|sqlite|sqlite3)$/i.test(file.name) ? "sqlite"
        : /\.json$/i.test(file.name) ? "json" : "csv";
      format(kind);
      if (!file.size) throw new Error("Choose a file with at least one product.");
      if (file.size > (kind==="sqlite" ? 5000000 : 500000))
        throw new Error("Choose a CSV or JSON up to 500 KB, or a SQLite file up to 5 MB.");
      const bytes = new Uint8Array(await file.arrayBuffer());
      let raw = "";
      if (kind==="sqlite") {
        for (let i=0;i<bytes.length;i+=8192)
          raw+=String.fromCharCode(...bytes.subarray(i,i+8192));
        raw=btoa(raw);
      } else {
        try {
          raw=new TextDecoder("utf-8",{fatal:true}).decode(bytes);
        } catch {
          throw new Error("Save this file as UTF-8 CSV or JSON and try again.");
        }
      }
      const result=await api<Preview>("products/import",{
        content:raw, source:kind, preview:true, destination:data.user.org,
      });
      if(result.destination!==data.user.org) throw new Error("The company changed. Refresh before importing.");
      set(result);
      save(raw);
    } catch (e) {
      fail(e instanceof Error ? e.message : "Could not read the file.");
    } finally {
      wait(false);
    }
  }
  const visible=preview?.items.filter(item=>matches(q,item.sku,item.name,item.category))??[];
  return (
    <>
      <section className="sale-entry">
        <div><small>Import into</small><strong>{data.user.company}</strong></div>
        <p>Only new products will be added. Your existing catalogue, orders and accounts stay intact.</p>
        {data.user.role==="owner" && data.products.length>0 && <small>
          To keep your own products separate from training data, create an empty company in Workspace first.
        </small>}
        <a className="template" href="/enterpriseos-products.csv"
           download="enterpriseos-products.csv"><Download /> Download blank CSV template</a>
        <details>
          <summary>File formats and required fields</summary>
          <p>Include SKU, name and kind. Finished products need price_inr. Components with opening stock need opening_cost_inr. Use whole units and rupees without currency symbols.</p>
          <p>CSV and JSON files can be up to 500 KB. JSON accepts a product array or an object with a products array. SQLite files can be up to 5 MB and must have a plain products table. Use the template headings for all formats.</p>
          <p>Import up to 500 products per file. For a different database, export its product columns to CSV. Exclude unrelated or confidential information.</p>
        </details>
      </section>
      <label>Catalogue file
        <input type="file" accept=".csv,.json,.sqlite,.sqlite3,.db" disabled={busy}
          onChange={e=>void choose(e.target.files?.[0])}/>
      </label>
      <input type="hidden" name="content" value={content}/>
      <input type="hidden" name="source" value={source}/>
      {busy && <p role="status">Checking products…</p>}
      {error && <p role="alert">{error}</p>}
      {preview && <>
        <div>
          <strong>{preview.count===1?"1 new product":num(preview.count)+" new products"}</strong>
          <small>{preview.components} {preview.components===1?"component":"components"} · {preview.count-preview.components} finished {preview.count-preview.components===1?"product":"products"}</small>
        </div>
        {preview.count>5 && <label>Search preview
          <input type="search" value={q} onChange={event=>filter(event.target.value)} placeholder="Name, SKU or category"/>
        </label>}
        <div className="scroll product-preview">
          <table>
            <thead><tr><th>Product / SKU</th><th>Type</th><th>Opening</th><th>Unit cost / price</th></tr></thead>
            <tbody>{visible.map(item=><tr key={item.sku}>
              <td className="wrap">{item.name}<small>{item.sku} · {item.category}</small>{item.description && <small>{item.description}</small>}</td>
              <td>{item.kind}</td>
              <td>{num(item.opening)} {item.unit}<small>Min. {num(item.minimum)}</small></td>
              <td>{money(item.price||item.opening_cost||0)}</td>
            </tr>)}</tbody>
          </table>
          {!visible.length && <p>No matching products.</p>}
        </div>
        <label className="confirm-import"><input type="checkbox" required name="reviewed"/>
          I checked all {num(preview.count)} products and the destination company.</label>
      </>}
      <footer><button disabled={!preview||busy} className="primary">Import products</button></footer>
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
              <CatalogueExport data={data} />
              <button
                onClick={() =>
                  open({
                    title: "Import products",
                    path: "products/import",
                    message: "Products imported",
                    body: <ImportFields data={data} />,
                    payload: (f) => ({ content: f.get("content"), source: f.get("source"), destination: data.user.org, preview: false }),
                  })
                }
              >
                <Upload /> Upload catalogue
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
                            Built {num(p.built ?? 0)} · Shipped less restocked{" "}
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
                ? "Add a product or upload your CSV, JSON or SQLite catalogue."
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

function SaleFields({ products, data }: { products: Product[]; data: Workspace }) {
  const stock = products.filter(p => p.available > 0);
  const [lines, set] = useState([{sku: stock[0]?.sku ?? "", units: "1"}]);
  const next = stock.find(p => !lines.some(l => l.sku === p.sku));
  const selected = lines.map(l => stock.find(p => p.sku === l.sku)!);
  const total = lines.reduce((a,l,i) => a + Number(l.units) * (selected[i]?.price ?? 0), 0);
  return (
    <>
      <div className="fields">
        <label>Sales order number<input {...code} name="id" placeholder="SO-1001" /></label>
        <label>Customer name
          <input name="customer" list="buyers" required maxLength={80} />
          <datalist id="buyers">
            {data.contacts.filter(c=>c.kind==="Customer").map(c=><option key={c.name} value={c.name} />)}
          </datalist>
        </label>
      </div>
      {lines.map((line,i) => {
        const item=selected[i];
        return <section className="sale-entry" key={i}>
          <div className="split">
            <strong>Item {i+1}</strong>
            {lines.length>1 && <button type="button" className="link" onClick={()=>set(lines.filter((_,j)=>i!==j))}>Remove</button>}
          </div>
          <div className="sale-fields">
            <label>Finished product
              <select name="sku" required value={line.sku}
                onChange={e=>set(lines.map((v,j)=>j===i?{sku:e.target.value,units:"1"}:v))}>
                {stock.map(p=><option key={p.sku} value={p.sku}
                  disabled={lines.some((l,j)=>j!==i && l.sku===p.sku)}>{p.name} · {p.sku}</option>)}
              </select>
            </label>
            <label>Order quantity
              <input {...numberField} name="units" min={1} max={Math.min(1000000,item.available)}
                value={line.units} onChange={e=>set(lines.map((v,j)=>j===i?{...v,units:e.target.value}:v))} />
            </label>
          </div>
          <input type="hidden" name="price" value={item.price} />
          <div className="split">
            <small>{num(item.available)} {item.unit} available · {money(item.price ?? 0)} each</small>
            <b>{money(Number(line.units)*(item.price??0))}</b>
          </div>
        </section>;
      })}
      {next && lines.length<20 &&
        <button type="button" onClick={()=>set([...lines,{sku:next.sku,units:"1"}])}><Plus /> Add product line</button>}
      <div className="ledger">
        <div>Order value before tax<b>{money(total)}</b></div>
      </div>
      <small>Booking reserves every line together. Dispatch reduces stock when you ship.</small>
      <footer><button className="primary">Book order</button></footer>
    </>
  );
}

function MoveFields({o,returns}:{o:Sale;returns:boolean}) {
  const legacy = o.moves.some(m=>m.kind==="Return" && !m.dispatch);
  const sources = o.moves.filter(m=>m.kind==="Dispatch").map(m=>{
    const limits = o.lines.map(l=>{
      const sent = m.lines.find(line=>line.sku===l.sku)?.units??0;
      const claimed = o.moves.filter(r=>r.dispatch===m.id)
        .reduce((n,r)=>n+(r.lines.find(line=>line.sku===l.sku)?.units??0),0);
      return Math.min(l.sent-l.returned,sent-claimed);
    });
    return {id:m.id,stamp:m.stamp,limits};
  }).filter(s=>s.limits.some(n=>n>0));
  const [source,pick]=useState(legacy?"":sources[0]?.id??"");
  const [hold,setHold]=useState(false);
  const dispatch=sources.find(m=>m.id===source);
  const max = returns ? (dispatch?.limits??o.lines.map(l=>l.sent-l.returned)) : o.lines.map(l=>l.remaining);
  const [qty,set] = useState(max.map(n=>returns?"0":String(n)));
  const [ref]=useState(()=>(returns?"RET-":"DSP-")+crypto.randomUUID().slice(0,8).toUpperCase());
  const total=qty.reduce((sum,x)=>sum+Number(x),0);
  return <>
    <div><h2>{o.customer}</h2>
      <p>{returns?"Record the units received from this shipment. Separate damaged or uncertain goods from resellable items.":"Enter the quantities leaving stock now. Set a line to zero to ship it later."}</p>
    </div>
    {returns && !legacy && <label>Original dispatch
      <select name="dispatch" required value={source} onChange={event=>{
        pick(event.target.value);
        set(o.lines.map(()=>"0"));
      }}>
        {sources.map(m=><option key={m.id} value={m.id}>{m.id} · {day(m.stamp)}</option>)}
      </select>
    </label>}
    {returns && <label>Condition
      <select name="condition" value={hold?"hold":"good"} onChange={event=>setHold(event.target.value==="hold")}>
        <option value="good">Saleable · restore to stock now</option>
        <option value="hold">Damaged or uncertain · hold for inspection</option>
      </select>
      <small>{hold?"Stock and customer credit will wait for inspection.":"Confirm that every item can be sold again. Credits are issued separately."}</small>
    </label>}
    <label>{returns?"Return reference":"Dispatch reference"}
      <input name="ref" {...code} defaultValue={ref} />
    </label>
    {o.lines.map((l,i)=>max[i]>0 && <div className="sale-fields sale-entry" key={l.sku}>
      <div><strong>{l.sku}</strong>
        <small>{num(max[i])} {returns?"eligible for return":"waiting to ship"}</small>
      </div>
      <label>{returns?"Return":"Dispatch"} {l.sku}
        <input {...numberField} name={"qty-"+i} max={max[i]} value={qty[i]}
          onChange={e=>set(qty.map((x,j)=>j===i?e.target.value:x))} />
      </label>
    </div>)}
    {returns && <label>Return reason<input name="reason" maxLength={80} required /></label>}
    <footer>
      <span>{num(total)} units</span>
      <button className="primary" disabled={total<=0}>{returns?"Confirm return":"Confirm dispatch"}</button>
    </footer>
  </>;
}

function movement(o:Sale,returns=false):Editor {
  return {
    title:(returns?"Customer return · ":"Dispatch · ")+o.id,
    path:"sales/"+o.id+(returns?"/returns":"/dispatch"),
    message: o.id + (returns?" · Return recorded":" · Dispatch recorded"),
    body:<MoveFields o={o} returns={returns} />,
    payload:f=>({
      id:orderKey(str(f,"ref")),
      expected_moves:o.moves.length,
      lines:o.lines.map((l,i)=>({sku:l.sku,units:Number(str(f,"qty-"+i))})).filter(l=>l.units>0),
      ...(returns?{reason:str(f,"reason"),dispatch:str(f,"dispatch")||null,inspect:str(f,"condition")==="hold"}:{})
    })
  };
}

function inspection(o:Sale,m:Sale["moves"][number]):Editor {
  return {
    title:"Inspect return · "+m.id,
    path:"sales/"+o.id+"/returns/"+m.id+"/inspect",
    message:"Inspection completed for "+m.id,
    payload:f=>({decision:str(f,"decision"),note:str(f,"note")}),
    body:<>
      <h2>{o.id} · {o.customer}</h2>
      <p>{m.lines.map(l=>num(l.units)+" × "+l.sku).join(", ")} · {m.reason}</p>
      <label>Inspection result
        <select name="decision" defaultValue="" required>
          <option value="" disabled>Select a result</option>
          <option value="Restocked">Saleable · restore all units</option>
          <option value="Damaged">Damaged · keep all units out of stock</option>
        </select>
      </label>
      <label>Inspection note<input name="note" required maxLength={80}/></label>
      <small>The decision applies to this entire return and cannot be changed. Finance can then issue the credit.</small>
      <footer><button className="primary">Save inspection</button></footer>
    </>
  };
}

function damageAction(company: string, {o, m, sku, remaining}: ReturnType<typeof unresolvedDamage>[number]): Editor {
  return {
    title: "Record outcome · " + sku,
    path: "sales/" + o.id + "/returns/" + m.id + "/damage",
    message: "Outcome recorded for " + m.id + " · " + sku,
    payload: f => ({
      id: orderKey(str(f,"id")), company, sku, expected_remaining: remaining,
      outcome: str(f,"outcome"), units: Number(str(f,"units")), note: str(f,"note"),
    }),
    body: <>
      <div>
        <h2>{o.id} · {o.customer}</h2>
        <p>{m.id} · {num(remaining)} × {sku} awaiting action</p>
        <small>{m.inspection_note}</small>
      </div>
      <div className="fields">
        <label>Outcome reference<input name="id" placeholder="FIX-001" {...code} /></label>
        <label>Units processed<input name="units" {...numberField} min={1} max={remaining} /></label>
      </div>
      <label>Outcome
        <select name="outcome" defaultValue="" required>
          <option value="" disabled>Choose an outcome</option>
          <option value="Repaired">Repaired · return to saleable stock</option>
          <option value="Disposed">Disposed · permanently remove from the queue</option>
        </select>
      </label>
      <label>Outcome note<input name="note" required maxLength={80} /></label>
      <small>This entry is permanent. Customer credits stay unchanged. Record any repair costs separately.</small>
      <footer><button className="primary">Save outcome</button></footer>
    </>,
  };
}

function cancelOrder(o:Sale):Editor {
  return {
    title:"Cancel "+o.id,
    path:"sales/"+o.id+"/cancel",
    message:o.id+" cancelled",
    payload:f=>({reason:str(f,"reason")}),
    body:<>
      <p>Release all units reserved for {o.customer} on {o.id}.</p>
      <label>Cancellation reason<input required maxLength={80} name="reason" /></label>
      <footer><button className="primary">Confirm cancellation</button></footer>
    </>
  };
}

export function Sales({data,reload,go}:Props & {go:(view:number)=>void}) {
  const {open,dialog,notice}=useEditor(reload);
  const [q,set]=useState(""),[state,filter]=useState("All orders");
  const products=data.products.filter(p=>p.kind==="Finished");
  const can=(s:string)=>data.user.permissions.includes(s);
  const available=products.some(p=>p.available>0);
  const prices=can("sell")||can("finance");
  const damaged=can("dispatch") ? unresolvedDamage(data.sales) : [];
  const checks=data.sales.flatMap(o=>o.moves.filter(m=>m.decision==="Pending").map(m=>({o,m})));
  const rows=data.sales.filter(o=>
    (state==="All orders" || (state==="With returns"?o.lines.some(l=>l.returned>0):o.state===state)) &&
    matches(q,o.id,o.customer,o.creator,...o.lines.map(l=>l.sku),...o.moves.map(m=>m.id)));
  return <div className="stack commerce">
    {notice}
    {checks.length>0 && can("dispatch") && <section className="panel padded">
      <h2>Returns awaiting inspection</h2>
      {checks.map(({o,m})=><div key={m.id} className="split credit-entry">
        <div><strong>{o.id} · {o.customer}</strong>
          <small>{m.id} · {m.lines.map(l=>num(l.units)+" × "+l.sku).join(", ")} · {m.reason}</small>
        </div>
        <button onClick={()=>open(inspection(o,m))}>Inspect return</button>
      </div>)}
    </section>}
    {damaged.length>0 && <section className="panel padded">
      <h2>Damaged returns</h2>
      {damaged.map(line=><div key={line.m.id+"/"+line.sku} className="split credit-entry">
        <div>
          <strong>{num(line.remaining)} × {line.sku} · {line.o.customer}</strong>
          <small>{line.o.id} · {line.m.id} · {line.m.inspection_note}</small>
        </div>
        <button onClick={()=>open(damageAction(data.user.org,line))}>Record outcome</button>
      </div>)}
    </section>}
    {can("sell") && !available && <section className="panel padded">
      <h2>No finished stock available</h2>
      <p>{can("catalog")?"Add a finished product with opening stock or match it to a completed model.":"Ask your manager to add stock or complete a build."}</p>
      <button className="link" onClick={()=>go(14)}>View products <ArrowRight /></button>
    </section>}
    <section className="panel">
      <div className="toolbar">
        <SearchBox value={q} set={set} hint="Search orders, customers or SKUs" />
        <select aria-label="Order state" value={state} onChange={e=>filter(e.target.value)}>
          {["All orders","Booked","Partial","Dispatched","With returns","Cancelled"].map(v=><option key={v}>{v}</option>)}
        </select>
        {can("sell") && <button className="primary" disabled={!available} onClick={()=>open({
          title:"New sales order",path:"sales",message:"Order booked and stock reserved",
          body:<SaleFields products={products} data={data} />,
          payload:f=>({
            id:orderKey(str(f,"id")),customer:str(f,"customer"),
            lines:f.getAll("sku").map((v,i)=>({
              sku:String(v),units:Number(f.getAll("units")[i]),price:Number(f.getAll("price")[i])
            }))
          })
        })}><Plus /> New sales order</button>}
      </div>
      {rows.length?<div className="scroll"><table>
        <thead><tr>
          <th>Order</th><th>Customer</th><th>Products</th>
          {prices && <th>Order value</th>}<th>Status</th><th>Action</th>
        </tr></thead>
        <tbody>{rows.map(o=><tr key={o.id}>
          <td className="wrap"><strong>{o.id}</strong><small>{day(o.created_at)}</small>
            {o.moves.length>0 && <details className="move-log">
              <summary>History ({o.moves.length})</summary>
              {o.moves.map(m=><div key={m.id}><strong>{m.kind} · {m.id}</strong>
                <small>{m.lines.map(l=>num(l.units)+" × "+l.sku).join(", ")}</small>
                <small>{day(m.stamp)} · {m.creator}</small>{m.reason && <small>{m.reason}</small>}
                {m.kind==="Return" && <small>{m.dispatch && m.dispatch+" · "}{m.decision??"Restocked"}</small>}
                {m.inspector && <small>{m.inspector} · {m.inspected_at && day(m.inspected_at)} · {m.inspection_note}</small>}
                {m.actions?.map(a=><div key={a.id}>
                  <strong>{a.outcome} · {num(a.units)} × {a.sku}</strong>
                  <small>{a.id} · {day(a.stamp)} · {a.creator} · {a.note}</small>
                </div>)}
                {m.kind==="Dispatch" && m.billed && <small>Invoiced</small>}
              </div>)}
            </details>}
          </td>
          <td className="wrap">{o.customer}<small>By {o.creator}</small></td>
          <td className="wrap">{o.lines.map(l=><div className="sale-item" key={l.sku}>
            <strong>{num(l.units)} × {l.sku}</strong>
            <small>{products.find(p=>p.sku===l.sku)?.name}{prices && " · "+money(l.price??0)+" each"}</small>
            {o.state!=="Cancelled" && <small>{num(l.sent)} sent · {num(l.remaining)} open{l.returned>0?" · "+num(l.returned)+" returned":""}</small>}
          </div>)}</td>
          {prices && <td>{money(o.lines.reduce((a,l)=>a+l.units*(l.price??0),0))}</td>}
          <td className="wrap">
            <span className={"tag "+(o.state==="Booked"?"Ready":o.state==="Dispatched"?"Approved":"Awaiting")}><i />{o.state}</span>
            {o.invoiced && <small>{o.moves.some(m=>m.kind==="Dispatch"&&!m.billed)?"Unbilled shipment":"Invoiced"}</small>}
            {o.lines.some(l=>l.returned>0) && <small>Goods returned</small>}
            <small>{o.note}</small>
          </td>
          <td><div className="actions">
            {can("dispatch") && o.lines.some(l=>l.remaining>0) && <button onClick={()=>open(movement(o))}>Dispatch</button>}
            {can("dispatch") && o.lines.some(l=>l.sent>l.returned) && <button onClick={()=>open(movement(o,true))}>Record return</button>}
            {can("sell") && !o.invoiced && o.state==="Booked" && <button onClick={()=>open(cancelOrder(o))}>Cancel</button>}
            {can("finance") && o.state!=="Cancelled" && <button className="link" onClick={()=>go(17)}>Billing</button>}
          </div></td>
        </tr>)}</tbody>
      </table></div>:<div className="empty">{data.sales.length?"No matching orders.":"No sales orders yet."}</div>}
      <div className="foot">{rows.length} orders<span>{prices?"Original amounts before GST":"Confirm physical movements only"}</span></div>
    </section>
    {dialog}
  </div>;
}
