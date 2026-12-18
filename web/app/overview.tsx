import {ArrowUpRight,Boxes,Factory,ShoppingBag,Package,Wallet,ClipboardList,Truck,Plus,Users,ArrowRight} from "lucide-react";
import {num, money, remaining, unresolvedDamage, type Workspace} from "./data";

export const isLow = (p:Workspace["products"][number]) => p.minimum>0 && p.available<=p.minimum;

export function Overview({data,go}:{data:Workspace;go:(i:number)=>void}){
  const {products,sales,orders,jobs,costs,user}=data;
  const can=(s:string)=>user.permissions.includes(s);
  const held=orders.filter(o=>o.status==="On hold").length;
  const pending=orders.filter(o=>remaining(o)>0);
  const reserved=jobs.filter(j=>j.state==="Reserved");
  const finished=products.filter(p=>p.kind==="Finished");
  const low=products.filter(isLow).sort((a,b)=>a.available/a.minimum-b.available/b.minimum);
  const booked=sales.filter(o=>o.state==="Booked" || o.state==="Partial");
  const dispatched=sales.filter(o=>o.lines.some(l=>l.sent>l.returned));
  const value=(rows:typeof sales,sent=false)=>money(rows.reduce((n,o)=>
    n+o.lines.reduce((sum,l)=>sum+(sent?l.sent-l.returned:l.remaining)*(l.price??0),0),0));
  const shopping=can("sell")||can("finance");
  const pipeline=can("dispatch")||shopping;
  const empty=!products.length && can("catalog");
  const actions:[number,string,number][]=[];
  if (pipeline) actions.push([15,can("dispatch")?"Orders to dispatch":"Awaiting dispatch",booked.length]);
  if (can("dispatch")) actions.push([15,"Returns awaiting inspection",sales.flatMap(o=>o.moves).filter(m=>m.decision==="Pending").length]);
  if (can("dispatch")) {
    const units = unresolvedDamage(sales).reduce((sum, line) => sum + line.remaining, 0);
    if (units) actions.push([15, "Damaged units awaiting action", units]);
  }
  if (can("stock")) actions.push([8,"Reserved production orders",reserved.length]);
  if (can("receive")) actions.push([1,"Deliveries past due",pending.filter(o=>o.due<data.today).length]);
  if (can("finance")) actions.push([4,"Invoices on hold",held],[10,"Batches awaiting costs",costs?.pending??0]);
  actions.push([14,"Items at or below minimum",low.length]);
  const tiles:[typeof Boxes,string,string,string,number][]=[];
  if(shopping) tiles.push(
    [ShoppingBag,"Open sales",value(booked),num(booked.length)+" awaiting dispatch",15],
    [Truck,"Net dispatched",value(dispatched,true),"After customer returns",15]);
  if (costs) tiles.push(
    [Boxes,"Component stock",money(data.component_value??0),"Value on hand",14],
    [Wallet,"Production cost",money(costs.total),num(costs.units)+" units completed",10]);
  else {
    tiles.push([Package,"Finished products",num(finished.length),"Listed in Products",14],
      [Boxes,"Low stock",num(low.length),"At or below minimum",14]);
    if(can("stock")) tiles.push([Factory,"Production queue",num(reserved.length),"Reserved orders",8],
      can("receive")?[Truck,"Open deliveries",num(pending.length),"Waiting for stock",1]:[ClipboardList,"Designs",num(data.designs.length),"Saved revisions",3]);
  }
  const breakdown:[string,number][] = costs ? [["Materials",costs.materials],["Labour",costs.labour],["Overhead",costs.overhead]]:[];
  return <div className="stack commerce">
    {empty && <section className="panel start-box">
      <div><small>COMPANY SETUP</small><h2>Add your first product</h2>
      <p>Enter your products and opening stock, or upload a CSV, JSON or SQLite catalogue for {user.company}.</p></div>
      <div className="actions"><button className="primary" onClick={()=>go(14)}><Plus/> Add or import products</button>
      <button onClick={()=>go(6)}><Users/>Invite team</button></div>
    </section>}
    <section className="stats overview-stats">{tiles.map(([Icon,title,number,sub,target])=>
      <article key={title}><button onClick={()=>go(target)}><span><Icon/>{title}</span><ArrowUpRight/></button>
      <b>{number}</b><small>{sub}</small></article>)}</section>
    <div className="overview-grid">
      <section className="panel padded"><h2>Work queue</h2>
        <p>Open a row to see the underlying records.</p>
        <div className="queue">{actions.map(([target,label,n])=>
          <button key={label} onClick={()=>go(target)}>{label}<b className={n?"needs":""}>{n}</b><ArrowRight/></button>)}</div>
      </section>
      {costs?<section className="panel padded">
        <div className="split"><h2>Production costs</h2><button className="link" onClick={()=>go(10)}>View batches <ArrowUpRight/></button></div>
        <p>All completed batches, before dispatch</p>
        <div className="cost-strip" aria-hidden="true">{breakdown.map(([k,v])=><span key={k} style={{width:(100*v/(costs.total||1))+"%"}}/>)}</div>
        {breakdown.map(([k,v])=><div key={k} className="split breakdown"><span><i/>{k}</span><strong>{money(v)}</strong></div>)}
        <small>{costs.pending ? num(costs.pending)+" batches still need labour and overhead." : costs.units?"Includes the latest cost revision for each batch.":"Complete a production order to see its costs here."}</small>
      </section>:<section className="panel padded"><h2>{pipeline?"Recent orders":"Recent builds"}</h2>
        {pipeline ? sales.slice(0,5).map(o=><div className="split summary-record" key={o.id}><div><strong>{o.id}</strong><small>{o.customer} · {o.lines.length===1?num(o.lines[0].units)+" × "+o.lines[0].sku:o.lines.length+" products"}</small></div><span>{o.state}</span></div>):
          jobs.slice(0,5).map(j=><div key={j.id} className="split summary-record"><div>{j.id}<small>{j.model}</small></div><span>{j.state}</span></div>)}
        {!(pipeline?sales:jobs).length && <p>There are no records yet.</p>}
      </section>}
    </div>
    <section className="panel padded">
      <div className="split"><h2>Stock watch</h2><button className="link" onClick={()=>go(14)}>View products <ArrowUpRight/></button></div>
      {low.length?low.slice(0,5).map(p=><div className="stock-watch" key={p.sku}>
        <div><strong>{p.name}</strong><small>{p.sku} · {p.kind}</small></div>
        <progress value={p.available} max={p.minimum}/><span>{num(p.available)} / {num(p.minimum)} {p.unit}</span></div>):
        <p>{products.some(p=>p.minimum)?"All monitored items are above their minimum.":can("catalog")?"Set a minimum quantity in Products to get low-stock alerts here.":"No low-stock alerts."}</p>}
    </section>
    {shopping&&<small>Sales values cover all recorded orders in this view, before tax. Dispatch does not record payment or profit.</small>}
  </div>
}
