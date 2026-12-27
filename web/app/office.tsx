import { useEffect, useState, type ReactNode, type FormEvent } from "react";
import {
  ArrowRight,
  CheckCircle2,
  DatabaseBackup,
  Plus,
  Printer,
  Search,
  Send,
} from "lucide-react";
import {
  api,
  type Workspace,
  type Contact,
  day,
  money,
  num,
  orderKey,
} from "./data";
import { Dialog } from "./dialog";
import { SecretPanel } from "./access";

type Props = {
  data: Workspace;
  reload: () => Promise<void>;
  go: (view: number) => void;
};
type Editor = {
  title: string;
  path: string;
  submit: string;
  fields: ReactNode;
  body: (f: FormData) => unknown;
};
const val = (f: FormData, k: string) => String(f.get(k) ?? "").trim();
const cents = (f: FormData, k: string) => Math.round(Number(val(f, k)) * 100);
const code = {
  required: true,
  maxLength: 32,
  pattern: "[A-Za-z0-9][A-Za-z0-9_.\\-]*",
  title: "Letters, numbers, dots, dashes and underscores",
};
const amount = {
  type: "number",
  step: "0.01",
  min: 0,
  max: 5000000000000,
  required: true,
};
const errorText = (err: unknown) =>
  err instanceof Error ? err.message : "Unable to save this record.";

function useSheet(reload: Props["reload"]) {
  const [edit, open] = useState<Editor>(),
    [busy, wait] = useState(false),
    [error, fail] = useState(""),
    [notice, note] = useState("");
  function show(next?: Editor) {
    if (!busy) {
      fail("");
      note("");
      open(next);
    }
  }
  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!edit || busy) return;
    wait(true);
    fail("");
    try {
      const saved = await api<{ id?: string }>(
        edit.path,
        edit.body(new FormData(e.currentTarget)),
      );
      open(undefined);
      note((saved.id ? saved.id + " · " : "") + "Saved successfully");
      await reload();
    } catch (err) {
      fail(errorText(err));
    } finally {
      wait(false);
    }
  }
  return {
    show,
    feedback: (
      <>
        {notice && (
          <div className="op-message" aria-live="polite">
            <CheckCircle2 /> {notice}
          </div>
        )}
        {edit && (
          <Dialog title={edit.title} close={() => show()}>
            <form onSubmit={send}>
              <fieldset className="office stack" disabled={busy}>
                {edit.fields}
                {error && <p role="alert">{error}</p>}
                <footer>
                  <button type="button" onClick={() => show()}>
                    Close
                  </button>
                  <button className="primary">
                    {busy ? "Saving…" : edit.submit}
                  </button>
                </footer>
              </fieldset>
            </form>
          </Dialog>
        )}
      </>
    ),
  };
}
function useData<T>(path: string, data: Workspace) {
  const [state, set] = useState<{
    path: string;
    data: Workspace;
    value?: T;
    error?: string;
  }>();
  const [tries, retry] = useState(0);
  useEffect(() => {
    let current = true;
    api<T>(path)
      .then((value) => {
        if (current) set({ path, data, value });
      })
      .catch((err) => {
        if (current) set({ path, data, error: errorText(err) });
      });
    return () => {
      current = false;
    };
  }, [path, data, tries]);
  const active =
    state?.path === path && state.data === data ? state : undefined;
  return {
    r: active?.value,
    loading: active?.error ? (
      <div role="alert">
        {active.error}
        <button onClick={() => retry(tries + 1)}>Retry</button>
      </div>
    ) : (
      <p>Loading records…</p>
    ),
  };
}
function Summary({ rows }: { rows: [string, string, string][] }) {
  return (
    <section className="stats finance">
      {rows.map(([a, b, c]) => (
        <article key={a}>
          <span>{a}</span>
          <b>{b}</b>
          <small>{c}</small>
        </article>
      ))}
    </section>
  );
}
function Table({
  head,
  children,
  empty,
}: {
  head: string[];
  children: ReactNode;
  empty?: string;
}) {
  return (
    <div className="scroll">
      {empty ? (
        <div className="empty">{empty}</div>
      ) : (
        <table>
          <thead>
            <tr>
              {head.map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>{children}</tbody>
        </table>
      )}
    </div>
  );
}
function Month({
  month,
  set,
  max,
}: {
  month: string;
  set: (v: string) => void;
  max: string;
}) {
  return (
    <label className="month">
      Month
      <input
        type="month"
        min="2000-01"
        max={max}
        value={month}
        onChange={(e) => {
          const v = e.target.value;
          if (v && v <= max && v >= "2000-01") set(v);
        }}
      />
    </label>
  );
}
function Directory({ data, reload }: Props) {
  const { show, feedback } = useSheet(reload);
  const [query, search] = useState(""),
    [kind, filter] = useState("");
  const company = data.contacts.find((c) => c.kind === "Company");
  const records = data.contacts.filter(
    (c) =>
      c.kind !== "Company" &&
      (!kind || c.kind === kind) &&
      [c.name, c.phone, c.email, c.gstin]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  function edit(c?: Contact, seller = false) {
    show({
      title: seller ? "Seller profile" : c ? "Contact details" : "New contact",
      path: "contacts",
      submit: "Save contact",
      body: (f) => ({
        kind: seller ? "Company" : c?.kind || val(f, "kind"),
        name: val(f, "name"),
        phone: val(f, "phone"),
        email: val(f, "email"),
        address: val(f, "address"),
        region: val(f, "region"),
        gstin: val(f, "gstin").toUpperCase(),
        version: c?.version || 0,
      }),
      fields: (
        <>
          <div className="fields">
            {!seller && (
              <label>
                Contact type
                <select
                  name="kind"
                  disabled={!!c}
                  defaultValue={c?.kind ?? "Customer"}
                >
                  <option>Customer</option>
                  <option>Supplier</option>
                </select>
              </label>
            )}
            <label>
              Business name
              <input
                name="name"
                required
                maxLength={80}
                readOnly={!!c}
                defaultValue={c?.name ?? (seller ? data.user.company : "")}
              />
            </label>
            <label>
              Phone
              <input
                type="tel"
                name="phone"
                maxLength={30}
                defaultValue={c?.phone}
              />
            </label>
            <label>
              Email
              <input
                type="email"
                name="email"
                maxLength={120}
                defaultValue={c?.email}
              />
            </label>
            <label>
              GSTIN
              <input
                name="gstin"
                minLength={15}
                maxLength={15}
                required={seller}
                defaultValue={c?.gstin}
              />
            </label>
            <label>
              State code and name
              <input
                name="region"
                required={seller}
                maxLength={60}
                placeholder="29 Karnataka"
                defaultValue={c?.region}
              />
            </label>
          </div>
          <label>
            Billing address
            <textarea
              name="address"
              rows={3}
              maxLength={300}
              required={seller}
              defaultValue={c?.address}
            />
          </label>
          <small>
            Names link contacts to orders and are fixed after saving. For
            invoicing, add an address and state. Leave GSTIN empty for an
            unregistered customer.
          </small>
        </>
      ),
    });
  }
  return (
    <div className="office stack">
      {feedback}
      <section className="panel padded split">
        <div>
          <small>SELLER PROFILE</small>
          <h2>{company?.name ?? data.user.company}</h2>
          <p>
            {company
              ? company.gstin + " · " + company.region
              : "Complete your business details before invoicing."}
          </p>
        </div>
        <button onClick={() => edit(company, true)}>
          {company ? "Edit seller" : "Set up seller"}
        </button>
      </section>
      <section className="panel">
        <div className="toolbar">
          <label className="search">
            <Search />
            <input
              aria-label="Search contacts"
              value={query}
              placeholder="Search contacts"
              onChange={(e) => search(e.target.value)}
            />
          </label>
          <select
            aria-label="Filter contacts"
            onChange={(e) => filter(e.target.value)}
            value={kind}
          >
            <option value="">All contacts</option>
            <option>Customer</option>
            <option>Supplier</option>
          </select>
          <button className="primary" onClick={() => edit()}>
            <Plus />
            Add contact
          </button>
        </div>
        <Table
          head={["Business", "Type", "Contact", "GSTIN / State", "Action"]}
          empty={
            records.length
              ? ""
              : "No matching contacts. Add one or create an order."
          }
        >
          {records.map((c) => (
            <tr key={c.kind + c.name}>
              <td className="wrap">
                <strong>{c.name}</strong>
                <small>{c.address}</small>
              </td>
              <td>{c.kind}</td>
              <td>
                {c.phone || "—"}
                <small>{c.email}</small>
              </td>
              <td>
                {c.gstin || "—"}
                <small>{c.region}</small>
              </td>
              <td>
                <button onClick={() => edit(c)}>
                  {c.version ? "Edit" : "Complete details"}
                </button>
              </td>
            </tr>
          ))}
        </Table>
        <div className="foot">
          {records.length} contacts
          <span>Order names appear here automatically.</span>
        </div>
      </section>
    </div>
  );
}

type Amounts = {
  revenue: number; cgst: number; local_tax: number; igst: number; total: number;
};
type BilledLine = Amounts & {
  sku: string; name: string; unit: string; units: number;
  price: number; hsn: string; rate: number;
};
type CreditPreview = Amounts & {
  movement: string; reason: string; decision?: string; lines: BilledLine[];
};
type Credit = CreditPreview & {id: string; dated: string};
type Bill = Amounts & {
  id: string;
  sale: string;
  dated: string;
  balance: number;
  shipment: string;
  dispatch: string | null;
  credits: Credit[];
  pending: CreditPreview[];
  refunds: {id:string; amount:number; dated:string; method:string}[];
  payments: { dated: string; amount: number; method: string; id: string;
    reversed_on: string | null; reversed_by: string | null; reversal_reason: string | null;
  }[];
  details: {
    seller: Contact;
    buyer: Contact;
    ship_to: string;
    place: string;
    local: boolean;
    local_type: string;
    reverse_charge: boolean;
    lines: BilledLine[];
  };
};
type OrderForBilling=Workspace["sales"][number];
function openShipments(order:OrderForBilling) {
  if(order.moves.some(m=>m.kind==="Return" && !m.dispatch)) return [];
  return order.moves.filter(m=>m.kind==="Dispatch" && !m.billed);
}
function canBill(order:OrderForBilling) {
  return order.state!=="Cancelled" && (!order.invoiced || openShipments(order).length>0);
}
function initialScope(order?:OrderForBilling) {
  return order?.invoiced ? openShipments(order)[0]?.id ?? "" : "";
}

function IssueFields({ data, seller }: { data: Workspace; seller: Contact }) {
  const available = data.sales.filter(canBill);
  const [id, select] = useState(available[0]?.id ?? ""),
    [shipment, choose] = useState(initialScope(available[0])),
    [rates, setRates] = useState<Record<string,string>>({}),
    [place, setPlace] = useState<string>(),
    [reverse, toggle] = useState(false);
  const sale = available.find((s) => s.id === id);
  const options = sale ? openShipments(sale) : [];
  const delivery = options.find(m=>m.id===shipment);
  const buyer = data.contacts.find(
    (c) => c.kind === "Customer" && c.name === sale?.customer,
  );
  const region = place ?? buyer?.region ?? "";
  const local = region.slice(0, 2) === seller.region.slice(0, 2);
  const lines = (sale?.lines??[]).flatMap(line=>{
    if(!delivery) return [line];
    const sent=delivery.lines.find(m=>m.sku===line.sku);
    return sent?[{...line,units:sent.units}]:[];
  });
  const base = lines.reduce((a,l)=>a+l.units*(l.price??0),0);
  const tax = lines.reduce((sum,l)=>{
    const bps=Math.round(Number(rates[l.sku]||0)*100);
    if(reverse || !Number.isSafeInteger(bps) || bps<0 || bps>10000) return sum;
    const numerator=BigInt(l.units)*BigInt(l.price??0)*BigInt(bps);
    const divisor=BigInt(local?20000:10000);
    return sum+Number((numerator+divisor/BigInt(2))/divisor)*(local?2:1);
  },0);
  return (
    <>
      <label>
        Sales order
        <select
          name="sale"
          value={id}
          required
          onChange={(e) => {
            select(e.target.value);
            choose(initialScope(available.find(o=>o.id===e.target.value)));
            setPlace(undefined);
            setRates({});
            toggle(false);
          }}
        >
          {available.map((o) => (
            <option key={o.id} value={o.id}>
              {o.id} · {o.customer} · {o.lines.length} {o.lines.length===1?"product":"products"}
            </option>
          ))}
        </select>
      </label>
      {options.length>0 && <label>Invoice coverage
        <select name="dispatch" value={shipment} onChange={event=>{
          choose(event.target.value);
          setRates({});
        }}>
          {!sale?.invoiced && <option value="">Entire order · all quantities</option>}
          {options.map(m=><option key={m.id} value={m.id}>
            Dispatch {m.id} · {day(m.stamp)} · {m.lines.map(l=>l.sku+" × "+l.units).join(", ")}
          </option>)}
        </select>
        <small>{shipment?"Each remaining delivery will need its own invoice.":"A whole-order invoice prevents separate billing for future shipments."}</small>
      </label>}
      <input type="hidden" name="buyer_version" value={buyer?.version || 0} />
      {(!buyer?.address || !buyer.region) && (
        <p className="warning">
          Complete this customer’s billing address and state in Contacts before
          saving.
        </p>
      )}
      {lines.map(l=><section key={JSON.stringify([id,shipment,l.sku])} className="sale-entry">
        <div className="split">
          <strong>{l.sku} · {num(l.units)} × {money(l.price??0)}</strong>
          <b>{money(l.units*(l.price??0))}</b>
        </div>
        <input type="hidden" name="sku" value={l.sku}/>
        <div className="tax-fields">
          <label>HSN code
            <input name="hsn" pattern="[0-9]{4}([0-9]{2}){0,2}" required inputMode="numeric"/>
          </label>
          <label>GST rate (%)
            <input {...amount} max="100" name="rate" value={rates[l.sku]??""}
              onChange={e=>setRates({...rates,[l.sku]:e.target.value})}/>
          </label>
          <label>Verified unit cost (₹)
            <input {...amount} max="10000000" name="cost"/>
          </label>
        </div>
      </section>)}
      <div className="fields">
        <label>
          Place of supply
          <input
            required
            name="place"
            maxLength={60}
            placeholder="29 Karnataka"
            value={region}
            onChange={(e) => setPlace(e.target.value)}
          />
        </label>
        <label>
          Local tax
          <select key={id} name="local_type" disabled={!local}>
            <option>SGST</option>
            <option>UTGST</option>
          </select>
        </label>
        <label>
          Reverse charge
          <select
            name="reverse"
            value={reverse?"yes":"no"}
            onChange={(e) => toggle(e.target.value === "yes")}
          >
            <option value="no">No</option>
            <option value="yes">Yes</option>
          </select>
        </label>
      </div>
      <label>
        Delivery address
        <textarea
          key={id}
          name="ship"
          maxLength={300}
          rows={2}
          placeholder="Leave blank to use billing address"
        />
      </label>
      <div className="ledger">
        <div>
          Taxable value<b>{money(base)}</b>
        </div>
        <div>
          {reverse ? "Reverse charge" : local ? "CGST + local tax" : "IGST"}
          <b>{money(tax)}</b>
        </div>
        <div>
          Invoice total<b>{money(base + tax)}</b>
        </div>
      </div>
      <small>
        Use the cost per unit from Finished goods or your opening records. Check
        the rate, place and details before saving. Issued records are locked.
        {shipment?"This covers only the selected dispatch.":"This covers the full order, including any units awaiting dispatch."} Ordinary domestic goods only.
      </small>
    </>
  );
}
function PrintBill({ b, credit, close, reverse }: {
  b: Bill; credit?: Credit; close: () => void; reverse:(id:string,amount:number)=>void;
}) {
  const d = b.details;
  const document = credit ?? b;
  const items=credit?.lines ?? d.lines;
  return (
    <Dialog title={(credit ? "Credit note · " : "Tax invoice · ") + document.id} close={close}>
      <div className="office stack invoice">
        <div className="split">
          <strong>{day(document.dated)}</strong>
          <span>Sales order {b.sale} · {b.dispatch?"Dispatch "+b.dispatch:b.shipment}</span>
        </div>
        {credit && <div>
          <strong>Against {b.id} dated {day(b.dated)}</strong>
          <p>Return {credit.movement} · {credit.reason}</p>
        </div>}
        <div className="fields">
          {[d.seller, d.buyer].map((c, i) => (
            <div key={i}>
              <small>{i ? "BILL TO" : "SUPPLIER"}</small>
              <h2>{c.name}</h2>
              <p>
                {c.address}
                <br />
                {c.region}
                <br />
                GSTIN {c.gstin || "Unregistered"}
              </p>
            </div>
          ))}
        </div>
        <div>
          Deliver to {d.ship_to}
          <small>
            Place of supply {d.place} · Reverse charge{" "}
            {d.reverse_charge ? "Yes" : "No"}
          </small>
        </div>
        <Table head={["Item", "HSN", "Quantity", "Unit price", "Taxable", "GST"]}>
          {items.map(l=><tr key={l.sku}>
            <td className="wrap">{l.name}<small>{l.sku}</small></td>
            <td>{l.hsn}</td>
            <td>{num(l.units)} {l.unit}</td>
            <td>{money(l.price)}</td>
            <td>{money(l.revenue)}</td>
            <td>{l.rate/100}%<small>{money(l.total-l.revenue)}</small></td>
          </tr>)}
        </Table>
        <div className="ledger">
          <div>Taxable amount<b>{money(document.revenue)}</b></div>
          {d.local ? <>
            <div>CGST<b>{money(document.cgst)}</b></div>
            <div>{d.local_type}<b>{money(document.local_tax)}</b></div>
          </> : <div>IGST<b>{money(document.igst)}</b></div>}
          <div>{credit?"Credit total":"Invoice total"}<b>{money(document.total)}</b></div>
        </div>
        {!credit && <>
        <strong>{b.balance<0?"Refund due":"Balance due"} {money(Math.abs(b.balance))}</strong>
        {b.credits.map(c=><small key={c.id}>{day(c.dated)} · Credit {c.id} · {money(c.total)}</small>)}
        {b.refunds.map(f=><small key={f.id}>{day(f.dated)} · Refund {f.id} · {f.method} · {money(f.amount)}</small>)}
        {b.payments.map((p) => (
          <small key={p.id}>
            {day(p.dated)} · {p.id} · {p.method} · {money(p.amount)}
            {p.reversed_on ? (
              <> · Reversed {day(p.reversed_on)}
                <span className="internal-note"> · @{p.reversed_by} · {p.reversal_reason}</span>
              </>
            ) : (
              !b.refunds.length && <button className="link" onClick={()=>reverse(p.id,p.amount)}>Reverse payment</button>
            )}
          </small>
        ))}
        </>}
        <p className="signature">Authorised signatory ____________________</p>
        <small>
          Local {credit?"credit note":"invoice"} record. Check any applicable e-invoice and filing
          requirements separately.
        </small>
        <button className="primary" onClick={() => window.print()}>
          <Printer />
          Print or save PDF
        </button>
      </div>
    </Dialog>
  );
}
function GstExport({bills,today}:{bills: Bill[];today:string}) {
  const [month,set] = useState(today.slice(0,7));
  const sales=bills.flatMap(b=>[
    {id:b.id,dated:b.dated,source:b,lines:b.details.lines,total:b.total,sign:1},
    ...b.credits.map(c=>({id:c.id,dated:c.dated,source:b,lines:c.lines,total:c.total,sign:-1}))
  ]).filter(r=>r.dated.startsWith(month+"-"));
  function download() {
    // Quote fields, including embedded separators. Neutralise spreadsheet formulas.
    const field = (v:string|number) => {
      let s=String(v).replace(/[\r\n\t]/g," ");
      if (!/^-?\d+(\.\d+)?$/.test(s) && /^[\s\uFEFF]*[=+\-@]/.test(s)) s="'"+s;
      return '"'+s.replaceAll('"','""')+'"';
    };
    const rupees=(n:number)=>(n/100).toFixed(2);
    const rows: (string|number)[][] = [
      ["Document type","Reference","Date","Original invoice","Seller GSTIN","Customer","Buyer GSTIN","Place of supply","Reverse charge","SKU","Item","HSN","Quantity","Unit","GST rate %","Taxable INR","CGST INR","SGST INR","UTGST INR","IGST INR","Total INR","Dispatch"],
      ...sales.flatMap(r=>r.lines.map(l=>{
        const d=r.source.details;
        const n=r.sign;
        return [n===1?"Invoice":"Credit note",r.id,r.dated,r.source.id,d.seller.gstin,d.buyer.name,d.buyer.gstin || "Unregistered",d.place,d.reverse_charge?"Yes":"No",l.sku,l.name,l.hsn,l.units*n,l.unit,l.rate/100,
          rupees(n*l.revenue),rupees(n*l.cgst),rupees(d.local_type==="SGST"?n*l.local_tax:0),
          rupees(d.local_type==="UTGST"?n*l.local_tax:0),rupees(n*l.igst),rupees(n*l.total),r.source.dispatch??""];
      }))
    ];
    const csv=rows.map(row=>row.map(field).join(",")).join("\r\n");
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob(["\uFEFF",csv],{type:"text/csv;charset=utf-8"}));
    a.download="GST-sales-"+month+".csv";
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),2000);
  }
  return <section className="panel padded split">
    <div>
      <h2>Monthly GST sales register</h2>
      <p>{sales.length} documents · {money(sales.reduce((sum,b)=>sum+b.total*b.sign,0))} net of credits</p>
      <small>One row per item. Credits reduce sales in the month issued. For review before filing.</small>
    </div>
    <Month month={month} set={set} max={today.slice(0,7)} />
    <button onClick={download} disabled={!sales.length}>Export GST CSV</button>
  </section>;
}
function Billing({ data, reload, go }: Props) {
  const { r, loading } = useData<Bill[]>("billing", data);
  const { show, feedback } = useSheet(reload);
  const [selected, pick] = useState<Bill>(),
    [credit,selectCredit] = useState<Credit>(),
    [unpaid, filter] = useState(false);
  if (!r) return loading;
  const seller = data.contacts.find((c) => c.kind === "Company");
  const ready = data.sales.some(canBill);
  const rows = r.filter((b) => !unpaid || b.balance > 0);
  const total = r.reduce((n,b)=>n+b.total-b.credits.reduce((a,c)=>a+c.total,0),0),
    due = r.reduce((n,b)=>n+Math.max(0,b.balance),0),
    owed = r.reduce((n,b)=>n+Math.max(0,-b.balance),0);
  const pending = r.flatMap(b=>b.pending.map(c=>({b,c})));
  function view(b:Bill,c?:Credit) {
    selectCredit(c);
    pick(b);
  }
  function approve(b:Bill,c:CreditPreview) {
    show({
      title: "Review credit · "+c.movement,
      path:"billing/"+encodeURIComponent(b.id)+"/credits",
      submit:"Issue credit note",
      body:()=>({movement:c.movement,expected_total:c.total}),
      fields:<>
        <div>
          <h2>{b.details.buyer.name}</h2>
          <p>{b.id} · {day(b.dated)} · Order {b.sale}</p>
          <p>Return reason · {c.reason}</p>
        </div>
        <div className="ledger">
          {c.lines.map(l=><div key={l.sku}>
            <span>{num(l.units)} × {l.sku}<small>{money(l.price)} each · GST {l.rate/100}%</small></span>
            <b>{money(l.revenue)}</b>
          </div>)}
          {b.details.local ? <>
            <div>CGST<b>{money(c.cgst)}</b></div>
            <div>{b.details.local_type}<b>{money(c.local_tax)}</b></div>
          </> : <div>IGST<b>{money(c.igst)}</b></div>}
          <div>Credit total<b>{money(c.total)}</b></div>
        </div>
        <strong>{b.balance<c.total?"Refund due":"Balance after credit"} {money(Math.abs(b.balance-c.total))}</strong>
        <small>{c.decision==="Damaged"?"Damaged items return to stock only after repair. Their original cost stays in expenses.":"The items have been restocked."} Issuing this credit is permanent. No money will be sent.</small>
      </>
    });
  }
  function create() {
    if (!seller) return;
    show({
      title: "New GST invoice",
      path: "billing",
      submit: "Record invoice",
      fields: <IssueFields data={data} seller={seller} />,
      body: (f) => ({
        sale: val(f, "sale"),
        dispatch: val(f, "dispatch") || null,
        seller_version: seller!.version,
        buyer_version: +val(f, "buyer_version"),
        lines: f.getAll("sku").map((sku,i)=>({
          sku:String(sku),
          rate:Math.round(Number(f.getAll("rate")[i])*100),
          unit_cost:Math.round(Number(f.getAll("cost")[i])*100),
          hsn:String(f.getAll("hsn")[i]).trim(),
        })),
        place: val(f, "place"),
        ship_to: val(f, "ship"),
        local_type: val(f, "local_type") || "SGST",
        reverse_charge: val(f, "reverse") === "yes",
      }),
    });
  }
  function pay(b: Bill) {
    const refund=b.balance<0;
    const amountDue=Math.abs(b.balance);
    show({
      title: (refund?"Refund · ":"Payment · ") + b.id,
      submit: refund?"Save refund":"Save payment",
      path: refund?"refunds":"payments",
      body: (f) => ({
        bill: b.id,
        id: orderKey(val(f, "id")),
        method: val(f, "method"),
        amount: cents(f, "amount"),
      }),
      fields: (
        <>
          <h2>
            {b.details.buyer.name} · {money(amountDue)} due
          </h2>
          <label>
            {refund?"Refund reference":"Payment reference"}
            <input name="id" {...code} />
          </label>
          <div className="fields">
            <label>
              {refund?"Amount refunded (₹)":"Amount received (₹)"}
              <input
                name="amount"
                {...amount}
                min=".01"
                max={amountDue / 100}
                defaultValue={amountDue / 100}
              />
            </label>
            <label>
              Method
              <select name="method">
                {["Bank", "UPI", "Cash", "Card", "Other"].map((m) => (
                  <option key={m}>{m}</option>
                ))}
              </select>
            </label>
          </div>
          <small>
            {refund?"Record money already returned to the customer.":"Record a payment already received."} No money will be transferred.
          </small>
        </>
      ),
    });
  }
  return (
    <div className="office stack">
      {feedback}
      <Summary
        rows={[
          ["Net invoiced",money(total), "Includes GST after credit notes"],
          ["Refunds due",money(owed), "Customer balances to settle"],
          [
            "Outstanding",
            money(due),
            r.filter((b) => b.balance > 0).length + " open invoices",
          ],
        ]}
      />
      {pending.length>0 && <section className="panel padded">
        <h2>Returns awaiting credit</h2>
        {pending.map(({b,c})=><div className="split credit-entry" key={c.movement}>
          <div>
            <strong>{b.details.buyer.name} · {money(c.total)}</strong>
            <small>{b.id} · Return {c.movement} · {c.reason}</small>
          </div>
          <button onClick={()=>approve(b,c)}>Review credit</button>
        </div>)}
      </section>}
      <section className="panel">
        <div className="toolbar">
          <button aria-pressed={unpaid} onClick={() => filter(!unpaid)}>
            Unpaid only
          </button>
          {!seller ? (
            <button className="primary" onClick={() => go(16)}>
              Set up seller <ArrowRight />
            </button>
          ) : !ready ? (
            <button onClick={() => go(15)}>
              View sales orders <ArrowRight />
            </button>
          ) : (
            <button className="primary" onClick={create}>
              <Plus />
              New invoice
            </button>
          )}
        </div>
        <Table
          head={[
            "Invoice / Order",
            "Customer",
            "Total",
            "Balance",
            "Status",
            "Action",
          ]}
          empty={
            rows.length
              ? ""
              : "No matching invoices. Complete your contacts and book a sales order first."
          }
        >
          {rows.map((b) => (
            <tr key={b.id}>
              <td>
                <button className="link" onClick={() => view(b)}>
                  {b.id}
                </button>
                <small>
                  {b.sale} · {day(b.dated)}{b.dispatch && " · "+b.dispatch}
                </small>
                {b.credits.map(c=><div key={c.id}>
                  <button className="link credit-link" onClick={()=>view(b,c)}>{c.id}</button>
                  <small>Credit · {money(c.total)}</small>
                </div>)}
              </td>
              <td className="wrap">{b.details.buyer.name}</td>
              <td>{money(b.total)}</td>
              <td>{money(Math.abs(b.balance))}</td>
              <td>
                {b.balance < 0 ? "Refund due"
                  : b.balance === 0 ? (b.credits.length ? "Settled" : "Paid")
                  : b.balance < b.total-b.credits.reduce((a,c)=>a+c.total,0) ? "Partial" : "Unpaid"}
              </td>
              <td>
                {b.balance !== 0 ? (
                  <button onClick={() => pay(b)}>{b.balance<0?"Record refund":"Record payment"}</button>
                ) : (
                  <button onClick={() => view(b)}>View invoice</button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </section>
      <small>
        Open an invoice or credit number to print it. Customer returns appear for review once the order is invoiced.
        Amounts reflect saved records only.
      </small>
      <GstExport bills={r} today={data.today} />
      {selected && <PrintBill b={selected} credit={credit} close={() => pick(undefined)}
        reverse={(id, amount)=>{
          pick(undefined);
          show({
            title: "Reverse payment · "+id,
            submit: "Confirm reversal",
            path: "payments/"+encodeURIComponent(id)+"/reverse",
            body: f=>({reason:val(f,"reason")}),
            fields: <>
              <p>Restore {money(amount)} to the balance on {selected.id}. This records a correction today and leaves the original payment in the history. No money will be sent.</p>
              <label>Reason for reversal<input required name="reason" maxLength={80} /></label>
            </>
          });
        }} />}
    </div>
  );
}

type Staff = { login: string; name: string; active: number; role: string };
type Wage = {
  employee: string;
  period: string;
  gross: number;
  net: number;
  half_days: number;
  daily: number;
  bonus: number;
  deductions: number;
  deduction_rate: number;
  rate_amount: number;
  paid: string | null;
  in_cost: number;
};
type People = {
  members: Staff[];
  attendance: { employee: string; dated: string; state: string }[];
  wages: Wage[];
};
function WageFields({
  person,
  days,
  period,
}: {
  person: Staff;
  days: number;
  period: string;
}) {
  const [daily, rate] = useState(""),
    [bonus, extra] = useState("0"),
    [deduct, cut] = useState("0"),
    [percent,setPercent] = useState("0");
  const gross =
    Math.round((Math.round(Number(daily) * 100) * days) / 2) +
    Math.round(Number(bonus) * 100);
  const bps = Math.round(Number(percent)*100);
  const rateAmount=Number.isSafeInteger(gross) && Number.isSafeInteger(bps)
    ? Number((BigInt(gross)*BigInt(bps)+BigInt(5000))/BigInt(10000)) : 0;
  const deductions=rateAmount+Math.round(Number(deduct)*100);
  return (
    <>
      <div>
        <h2>{person.name}</h2>
        <small>
          {period} · {days / 2} paid days
        </small>
      </div>
      <label>
        Daily pay (₹)
        <input
          name="daily"
          {...amount}
          min=".01"
          max="1000000"
          value={daily}
          onChange={(e) => rate(e.target.value)}
        />
      </label>
      <div className="fields">
        <label>
          Bonus (₹)
          <input
            name="bonus"
            {...amount}
            value={bonus}
            onChange={(e) => extra(e.target.value)}
          />
        </label>
        <label>
          Fixed deductions (₹)
          <input
            name="deductions"
            {...amount}
            value={deduct}
            onChange={(e) => cut(e.target.value)}
          />
        </label>
      </div>
      <label>
        Deduction rate (% of gross)
        <input {...amount} name="deduction_rate" max="100" value={percent} onChange={e=>setPercent(e.target.value)} />
        <small>Apply the rate you enter to gross pay including the bonus. Leave zero if the fixed amount covers all deductions.</small>
      </label>
      <label>
        Expense treatment
        <select name="allocation">
          <option value="expense">Count gross pay as payroll expense</option>
          <option value="included">Already included in product costs</option>
        </select>
      </label>
      <div className="ledger">
        <div>
          Gross wages<b>{money(gross)}</b>
        </div>
        <div>
          Total deductions<b>{money(deductions)}</b>
        </div>
        <div>
          Net pay<b>{money(gross - deductions)}</b>
        </div>
      </div>
      <small>
        Review the month before finalising. Unmarked days contribute no pay.
        Finalising locks this month’s attendance. Verify the deductions before saving.
      </small>
    </>
  );
}
function Pay({ data, reload }: Props) {
  const current = data.today.slice(0, 7);
  const [month, set] = useState(current),
    [login, pick] = useState("");
  const { r, loading } = useData<People>("people?period=" + month, data);
  const { show, feedback } = useSheet(reload);
  const person = r?.members.find((m) => m.login === login) ?? r?.members[0];
  if (!r || !person) return loading;
  const entries = r.attendance.filter((e) => e.employee === person.login);
  const days = entries.reduce(
    (n, e) => n + (e.state === "Absent" ? 0 : e.state === "Half day" ? 1 : 2),
    0,
  );
  const wage = r.wages.find((w) => w.employee === person.login);
  function mark(dated: string, state = "Present") {
    show({
      title: "Attendance · " + person!.name,
      path: "attendance",
      submit: "Save attendance",
      body: (f) => ({
        employee: person!.login,
        dated: val(f, "dated"),
        state: val(f, "state"),
      }),
      fields: (
        <>
          <label>
            Attendance date
            <input
              name="dated"
              required
              type="date"
              min={month + "-01"}
              max={
                month === current
                  ? data.today
                  : new Date(Date.UTC(+month.slice(0, 4), +month.slice(5), 0))
                      .toISOString()
                      .slice(0, 10)
              }
              defaultValue={dated}
            />
          </label>
          <label>
            Attendance status
            <select name="state" defaultValue={state}>
              <option>Present</option>
              <option>Half day</option>
              <option>Paid leave</option>
              <option>Absent</option>
            </select>
          </label>
          <small>
            Saving another status for the same day replaces the previous entry.
          </small>
        </>
      ),
    });
  }
  return (
    <div className="office stack">
      {feedback}
      <section className="panel toolbar">
        <label>
          Employee
          <select value={person.login} onChange={(e) => pick(e.target.value)}>
            {r.members.map((m) => (
              <option key={m.login} value={m.login}>
                {m.name} · @{m.login}
                {m.active ? "" : " (disabled)"}
              </option>
            ))}
          </select>
        </label>
        <Month month={month} max={current} set={set} />
        {!wage && !!person.active && (
          <button
            className="primary"
            onClick={() => mark(month === current ? data.today : month + "-01")}
          >
            <Plus />
            Mark attendance
          </button>
        )}
      </section>
      <Summary
        rows={[
          ["Paid days", String(days / 2), entries.length + " marked dates"],
          [
            "Gross pay",
            wage ? money(wage.gross) : "—",
            wage ? "Includes bonus" : "Pending review",
          ],
          [
            "Net pay",
            wage ? money(wage.net) : "—",
            wage?.paid
              ? "Paid " + day(wage.paid)
              : wage
                ? "Unpaid"
                : "Not finalised",
          ],
        ]}
      />
      <section className="panel padded split">
        <div>
          <h2>{person.name}</h2>
          <p>
            {wage
              ? money(wage.daily) +
                " daily · Bonus " +
                money(wage.bonus) +
                " · Deductions " +
                money(wage.deductions) +
                (wage.deduction_rate ? " (includes "+money(wage.rate_amount)+" at "+wage.deduction_rate/100+"%)" : "") +
                (wage.in_cost ? " · Included in product costs" : "")
              : month === current
                ? "Finalise payroll after the month ends."
                : "Check missing days before finalising pay."}
          </p>
        </div>
        {!wage ? (
          <button
            disabled={!entries.length || month === current}
            onClick={() =>
              show({
                title: "Review payroll",
                path: "payroll",
                submit: "Finalise payroll",
                fields: (
                  <WageFields period={month} days={days} person={person} />
                ),
                body: (f) => ({
                  employee: person.login,
                  period: month,
                  expected_half_days: days,
                  daily: cents(f, "daily"),
                  bonus: cents(f, "bonus"),
                  deductions: cents(f, "deductions"),
                  deduction_rate: cents(f,"deduction_rate"),
                  in_cost: val(f, "allocation") === "included",
                }),
              })
            }
          >
            Review payroll
          </button>
        ) : (
          !wage.paid && (
            <button
              onClick={() =>
                show({
                  title: "Record salary payment",
                  path: "payroll/paid",
                  submit: "Mark paid",
                  body: () => ({ employee: person.login, period: month }),
                  fields: (
                    <p>
                      Confirm you already paid {money(wage.net)} to{" "}
                      {person.name}. This records the payment without
                      transferring funds.
                    </p>
                  ),
                })
              }
            >
              Record payment
            </button>
          )
        )}
      </section>
      <section className="panel">
        <Table
          head={["Date", "Status", "Paid days", "Action"]}
          empty={
            entries.length ? "" : "No attendance for this employee this month."
          }
        >
          {entries.map((e) => (
            <tr key={e.dated}>
              <td>{day(e.dated)}</td>
              <td>{e.state}</td>
              <td>
                {e.state === "Absent" ? 0 : e.state === "Half day" ? 0.5 : 1}
              </td>
              <td>
                {wage || !person.active ? (
                  "Locked"
                ) : (
                  <button onClick={() => mark(e.dated, e.state)}>Edit</button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </section>
      <small>
        Monthly pay uses daily rates, with paid leave counted as a full day.
        You supply the fixed deductions and rate. Check statutory amounts separately.
      </small>
    </div>
  );
}

type Statement = {
  period: string;
  sales: number;
  gross: number;
  cost: number;
  expenses: number;
  payroll: number;
  net: number;
  tax: number;
  collections: number;
  reversals: number;
  credits: number;
  refunds: number;
  items: {
    id: string;
    dated: string;
    category: string;
    note: string;
    amount: number;
  }[];
};
function Profit({ data, reload }: Props) {
  const [month, set] = useState(data.today.slice(0, 7));
  const { r, loading } = useData<Statement>("profit?period=" + month, data);
  const { show, feedback } = useSheet(reload);
  if (!r) return loading;
  const lines: [string, number][] = [
    ["Invoiced sales excluding GST", r.sales+r.credits],
    ["Customer credit notes", -r.credits],
    ["Cost of sales", -r.cost],
    ["Gross profit", r.gross],
    ["Operating expenses", -r.expenses],
    ["Gross payroll outside product costs", -r.payroll],
    ["Operating profit / loss", r.net],
  ];
  function expense() {
    show({
      title: "Record expense",
      submit: "Save expense",
      path: "expenses",
      body: (f) => ({
        id: orderKey(val(f, "id")),
        category: val(f, "category"),
        note: val(f, "note"),
        dated: val(f, "dated"),
        amount: cents(f, "amount"),
      }),
      fields: (
        <>
          <div className="fields">
            <label>
              Expense reference
              <input name="id" {...code} />
            </label>
            <label>
              Expense date
              <input
                type="date"
                name="dated"
                required
                min={month + "-01"}
                max={
                  month === data.today.slice(0, 7)
                    ? data.today
                    : new Date(Date.UTC(+month.slice(0, 4), +month.slice(5), 0))
                        .toISOString()
                        .slice(0, 10)
                }
                defaultValue={
                  month === data.today.slice(0, 7) ? data.today : month + "-01"
                }
              />
            </label>
            <label>
              Category
              <input
                name="category"
                maxLength={80}
                placeholder="Rent or utilities"
                required
              />
            </label>
            <label>
              Expense amount (₹)
              <input name="amount" {...amount} min=".01" />
            </label>
          </div>
          <label>
            Expense note
            <input name="note" required maxLength={80} />
          </label>
          <small>
            Exclude costs already recorded in payroll or cost of sales.
          </small>
        </>
      ),
    });
  }
  return (
    <div className="office stack statement">
      {feedback}
      <div className="split">
        <Month month={month} set={set} max={data.today.slice(0, 7)} />
        <div className="actions">
          <button onClick={() => window.print()}>
            <Printer />
            Print
          </button>
          <button className="primary" onClick={expense}>
            <Plus />
            Add expense
          </button>
        </div>
      </div>
      <Summary
        rows={[
          ["Net sales", money(r.sales), "After credits, before GST"],
          ["Gross profit", money(r.gross), "Sales less cost of sales"],
          [
            r.net < 0 ? "Operating loss" : "Operating profit",
            money(r.net),
            month,
          ],
        ]}
      />
      <div className="office-grid">
        <section className="panel padded">
          <h2>{data.user.company} · {month}</h2>
          {lines.map(([k, v]) => (
            <div className="account-line" key={k}>
              <span>{k}</span>
              <strong className={v < 0 ? "red" : ""}>{money(v)}</strong>
            </div>
          ))}
        </section>
        <section className="panel padded">
          <h2>Collections and tax</h2>
          <div className="account-line">
            <span>Payments reversed</span>
            <b>{money(r.reversals)}</b>
          </div>
          <div className="account-line">
            <span>Customer refunds</span>
            <b>{money(r.refunds)}</b>
          </div>
          <div className="account-line">
            <span>Net collections</span>
            <b>{money(r.collections)}</b>
          </div>
          <div className="account-line">
            <span>Net GST charged</span>
            <b>{money(r.tax)}</b>
          </div>
          <p>
            Sales and cost use the invoice month. Credits reduce both in the month issued. Payments and refunds use the date
            recorded. Payroll uses the finalised pay period. Uninvoiced
            shipments and unfinished payroll are excluded.
          </p>
        </section>
      </div>
      <section className="panel">
        <div className="toolbar">
          <h2>Operating expenses</h2>
        </div>
        <Table
          head={["Reference", "Date", "Category", "Note", "Amount"]}
          empty={
            r.items.length
              ? ""
              : "No operating expenses entered for this month."
          }
        >
          {r.items.map((x) => (
            <tr key={x.id}>
              <td>{x.id}</td>
              <td>{day(x.dated)}</td>
              <td>{x.category}</td>
              <td className="wrap">{x.note}</td>
              <td>{money(x.amount)}</td>
            </tr>
          ))}
        </Table>
      </section>
    </div>
  );
}
type Snapshot = {
  enabled: boolean;
  error: boolean;
  files: { name: string; size: number }[];
};
type SnapshotCheck = {
  name: string;
  schema: number;
  includes_company: boolean;
  products: number | null;
};
function Backups({ data, reload }: Props) {
  const { r, loading } = useData<Snapshot>("backups", data);
  const { show, feedback } = useSheet(reload);
  const [chosen, choose] = useState("");
  const [checking, start] = useState("");
  const [result, save] = useState<SnapshotCheck>();
  const [error, fail] = useState("");
  async function verify(name: string) {
    if (checking) return;
    start(name);
    fail("");
    save(undefined);
    try {
      save(await api<SnapshotCheck>("backups/verify", {name, company: data.user.org}));
    } catch (err) {
      fail(errorText(err));
    } finally {
      start("");
    }
  }
  if (!r) return loading;
  return (
    <div className="office stack">
      {feedback}
      <section className="panel padded split">
        <div>
          <h2>{r.enabled ? "Encrypted daily snapshots" : "Test installation"}</h2>
          <p>
            {r.enabled
              ? "The app checks hourly while running. All companies are included."
              : "Snapshots are disabled on this isolated instance."}
          </p>
        </div>
        <button
          className="primary"
          disabled={!r.enabled}
          onClick={() =>
            show({
              title: "Create local backup",
              path: "backups",
              submit: "Create snapshot",
              body: () => ({}),
              fields: (
                <p>
                  The copy includes all companies and account password hashes.
                  Store this file privately. Signed-in sessions and pending
                  activation codes are excluded.
                </p>
              ),
            })
          }
        >
          <DatabaseBackup />
          Back up now
        </button>
      </section>
      {r.enabled && <SecretPanel backup />}
      {r.error && (
        <p role="alert">
          Automatic backup failed. Check disk space and folder permissions.
        </p>
      )}
      <section className="panel padded stack">
        <h2>Check a saved backup</h2>
        <p>Verify the checksum and database using this installation’s key. The check discards its temporary copy and leaves live records unchanged.</p>
        {checking && <p role="status">Checking snapshot…</p>}
        {error && <p role="alert">{error}</p>}
        {result && <div role="status" className="count-log">
          <strong>Snapshot verified</strong>
          <small>{result.name} · Schema {result.schema}</small>
          {result.includes_company && result.products !== null ?
            <p>{data.user.company} is included with {num(result.products)} {result.products === 1 ? "product" : "products"}.</p> :
            <p>This snapshot does not include {data.user.company}. Create a new backup to include this company.</p>}
          <small>Verification checks the saved file. Later changes are only included in newer snapshots.</small>
        </div>}
      </section>
      <section className="panel">
        <Table
          head={["Local snapshot", "Size", "Action"]}
          empty={
            r.files.length
              ? ""
              : "No snapshots yet. Use Back up now to create the first one."
          }
        >
          {r.files.map((x) => (
            <tr key={x.name}>
              <td>{x.name}<small>{x.name.endsWith(".eos") ? "Encrypted" : "Legacy · Unencrypted"}</small></td>
              <td>{num(Math.ceil(x.size / 1024))} KB</td>
              <td>
                <div className="actions">
                  {x.name.endsWith(".eos") &&
                    <button disabled={!!checking} onClick={() => void verify(x.name)}>Verify snapshot</button>}
                  <button onClick={() => choose(x.name)}>Recovery steps</button>
                </div>
              </td>
            </tr>
          ))}
        </Table>
      </section>
      {chosen && (
        <section className="panel padded stack">
          <h2>Recover a separate copy</h2>
          <p>
            From the project folder, run this command in PowerShell. It verifies
            the checksum and database before creating a new copy in
            .runtime/recovered. Your active database stays unchanged.
          </p>
          <code>.venv\Scripts\python.exe -m backend.recovery {chosen}</code>
          <p>
            {chosen.endsWith(".eos") && "Enter the backup key when prompted. "}
            The recovered database is unencrypted. Protect the copy and sign in with the password from the backup. Replace invitations and recovery codes.
          </p>
        </section>
      )}
      <small>
        Snapshots and checksums are in .runtime/backups. Keep both files
        together. Earlier SQLite snapshots stay unencrypted. Keep a protected copy off the device.
      </small>
    </div>
  );
}

type Reply = { source: string; lines: string[]; suggestions: string[] };
function Assistant({ data }: Props) {
  const [month, set] = useState(data.today.slice(0, 7)),
    [question, write] = useState(""),
    [reply, answer] = useState<Reply>(),
    [busy, wait] = useState(false),
    [error, fail] = useState("");
  const can = (s: string) => data.user.permissions.includes(s);
  const suggestions = [
    "Which items have low stock?",
    ...(can("finance")
      ? [
          "What is our profit or loss?",
          "Which invoices are unpaid?",
          "What are our production costs?",
          "How much salary is unpaid?",
        ]
      : []),
    ...(can("sell") || can("dispatch")
      ? ["How many sales orders are awaiting dispatch?"]
      : []),
    ...(can("design") ? ["How many units can we build now?"] : []),
    ...(can("read") ? ["Which suppliers have overdue deliveries?"] : []),
  ];
  async function ask(q: string) {
    if (busy || q.trim().length < 2) return;
    wait(true);
    fail("");
    answer(undefined);
    write(q);
    try {
      answer(
        await api<Reply>("advisor", { question: q.trim(), period: month }),
      );
    } catch (e) {
      fail(errorText(e));
    } finally {
      wait(false);
    }
  }
  return (
    <div className="office stack">
      <section className="panel padded stack">
        <div className="split">
          <h2>Ask about your records</h2>
          {can("finance") && (
            <Month
              month={month}
              set={(v) => {
                set(v);
                answer(undefined);
              }}
              max={data.today.slice(0, 7)}
            />
          )}
        </div>
        <form
          className="ask"
          onSubmit={(e) => {
            e.preventDefault();
            void ask(question);
          }}
        >
          <input
            aria-label="Business question"
            required
            minLength={2}
            maxLength={200}
            placeholder="Which items have low stock?"
            disabled={busy}
            value={question}
            onChange={(e) => {
              write(e.target.value);
              answer(undefined);
            }}
          />
          <button className="primary" disabled={busy}>
            <Send />
            Ask
          </button>
        </form>
        {error && <p role="alert">{error}</p>}
        {reply && (
          <div className="reply" aria-live="polite">
            <h2>{reply.source}</h2>
            {reply.lines.map((l, i) => (
              <p key={i}>{l}</p>
            ))}
          </div>
        )}
        <div className="questions">
          {(reply?.suggestions || suggestions).map((q) => (
            <button disabled={busy} key={q} onClick={() => void ask(q)}>
              {q}
            </button>
          ))}
        </div>
        <small>
          Local text matching selects a supported question. The server
          calculates answers from saved records. Month applies to profit and
          payroll. Other answers show current totals. This assistant has
          read-only access.
        </small>
      </section>
    </div>
  );
}
export function Office(props: Props & { view: number }) {
  const Screen =
    props.view === 16
      ? Directory
      : props.view === 17
        ? Billing
        : props.view === 18
          ? Pay
          : props.view === 19
            ? Profit
            : props.view === 20
              ? Backups
              : Assistant;
  return <Screen {...props} />;
}
