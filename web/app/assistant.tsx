import {useEffect, useRef} from "react";
import {api, remaining, type Workspace} from "./data";
import {roles} from "./access";
import {mountChat} from "./agent-chat.mjs";

function records(d: Workspace) {
  const can = (key:string) => d.user.permissions.includes(key);
  const finance = can("finance");
  const inbound = new Map(d.stock.map(p=>[p.sku,p.inbound]));
  return {
    company:d.user.company, role:roles[d.user.role], today:d.today,
    catalog:can("catalog"), sell:can("sell"), dispatch:can("dispatch"),
    receive:can("receive"), backup:can("backup"),
    prices:finance || can("sell"), ownSales:d.user.role==="sales",
    products:d.products.map(p=>({...p, inbound:inbound.get(p.sku)})),
    sales:finance || can("sell") || can("dispatch") ? d.sales : null,
    designs:can("design") ? d.designs : null,
    jobs:can("stock") ? d.jobs : null,
    deliveryPage:can("receive") ? "Deliveries" : "Suppliers",
    deliveries:can("read") ? d.orders.map(o=>({
      id:o.id, supplier:o.supplier, due:o.due, late:o.due<d.today, open:remaining(o),
    })) : null,
    holds:finance ? d.orders.filter(o=>o.status==="On hold").map(o=>({
      id:o.id, supplier:o.supplier, invoice:o.invoice, reason:o.issues.join(" "),
    })) : null,
    report:finance ? (question:string,period:string)=>api("advisor",{question,period}) : null,
  };
}

type Props = {
  data: Workspace;
  page: string;
  inline: boolean;
  go: (title:string)=>void;
};

export function Assistant(props: Props) {
  const host=useRef<HTMLDivElement>(null);
  const current=useRef(props);
  const {org,login,role}=props.data.user;
  useEffect(()=>{ current.current=props; },[props]);
  useEffect(()=>{
    const chat=mountChat(host.current!,{
      inline:props.inline,
      page:()=>current.current.page,
      scope:()=>records(current.current.data),
      go:(name:string)=>current.current.go(name),
      read:async()=>{
        const fresh=await api<Workspace>("workspace");
        // Discard stale responses after a role, workspace or session change.
        if (fresh.user.org!==org || fresh.user.login!==login || fresh.user.role!==role)
          throw Error("Workspace changed");
        return records(fresh);
      },
    });
    return ()=>chat.destroy();
  },[org,login,role,props.inline]);
  return <div ref={host} className={props.inline?"office":"agent-host"}/>;
}
