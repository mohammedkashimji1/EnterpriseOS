export type Part = {
  sku: string;
  name: string;
  units: number;
  price: number;
  received: number;
  returned: number;
  billed: number | null;
  bill_price: number | null;
};
export type Order = {
  id: string;
  supplier: string;
  due: string;
  status: string;
  invoice: string | null;
  lines: Part[];
  receipts: {
    delivered_on: string | null;
    id: string;
    units: number;
    sku: string;
    created_at: string;
  }[];
  issues: string[];
  variance: number | null;
  ordered_value: number;
  received_value: number;
  returned_value: number;
  billed_value: number;
  reviewed_at: string | null;
  created_at: string;
  invoice_at: string | null;
};
export type Job = {
  id: string;
  model: string;
  revision: string;
  quantity: number;
  state: "Reserved" | "Completed" | "Cancelled" | "Reversed";
  creator: string;
  created_at: string;
  updated_at: string;
  updated_by: string;
  reason: string;
  parts: {
    sku: string;
    name: string;
    units: number;
    lots: { id: string; units: number }[];
  }[];
};
export type SupplyReport = {
  today: string;
  model: {
    training: number;
    tested: number;
    enabled: boolean;
    brier: number | null;
    baseline: number | null;
  };
  suppliers: {
    supplier: string;
    completed: number;
    on_time: number;
    open: number;
    overdue: number;
    late_days: number;
    forecast: {
      samples: number;
      checks: number;
      buffer: number | null;
      reason: "improved" | "on_time" | "insufficient" | "no_gain" | "recent_no_gain";
      better: number;
      tied: number;
      worse: number;
      error_days: number | null;
      promised_error: number | null;
      recent_checks: number;
      recent_error_days: number | null;
      recent_promised_error: number | null;
    } | null;
  }[];
  deliveries: {
    id: string;
    supplier: string;
    due: string;
    delivered: string | null;
    pending: number;
    estimated: boolean;
    delay: number | null;
    risk: number | null;
    expected: string | null;
  }[];
};
export type Stock = {
  adjustment: number;
  reserved: number;
  consumed: number;
  returned: number;
  on_hand: number;
  available: number;
  sku: string;
  name: string;
  price: number;
  received: number;
  inbound: number;
  value: number;
};
export type Design = {
  model: string;
  revision: string;
  parts: { sku: string; units: number }[];
};
export type User = {
  login: string;
  name: string;
  role: string;
  company: string;
  org: string;
  permissions: string[];
  training: boolean;
  companies: { id: string; name: string; training: boolean }[];
};
let tenant = "";
export function scope(user: User | null) {
  tenant = user ? user.login + ":" + user.org : "";
}
export type Product = {
  adjustment: number;
  sku: string;
  name: string;
  kind: "Component" | "Finished";
  unit: string;
  category: string;
  description: string;
  opening: number;
  opening_cost?: number;
  price?: number;
  minimum: number;
  version: number;
  available: number;
  on_hand: number;
  booked: number;
  built?: number;
  dispatched?: number;
};
export type Contact = {
  kind: "Customer" | "Supplier" | "Company";
  name: string;
  phone: string;
  email: string;
  address: string;
  region: string;
  gstin: string;
  version: number;
};
export type Sale = {
  invoiced?: boolean;
  id: string;
  customer: string;
  lines: { sku: string; units: number; price?: number; sent: number; remaining: number; returned: number }[];
  moves: {
    id: string; kind: "Dispatch" | "Return"; reason: string; creator: string;
    stamp: string; lines: {sku: string; units: number; unresolved?: number}[];
    actions?: {
      id: string; sku: string; units: number; outcome: "Repaired" | "Disposed";
      creator: string; stamp: string; note: string;
    }[];
    dispatch: string | null; billed: boolean;
    decision: "Pending" | "Damaged" | "Restocked" | null;
    inspection_note: string | null; inspector: string | null; inspected_at: string | null;
  }[];
  state: "Booked" | "Partial" | "Dispatched" | "Cancelled";
  creator: string;
  created_at: string;
  updated_at: string;
  updated_by: string;
  note: string;
};
export function unresolvedDamage(sales: Sale[]) {
  return sales.flatMap(o => o.moves.flatMap(m =>
    m.lines.flatMap(l => l.unresolved ? [{o, m, sku: l.sku, remaining: l.unresolved}] : [])
  ));
}

export type Workspace = {
  contacts: Contact[];
  products: Product[];
  sales: Sale[];
  component_value?: number;
  costs?: {
    materials: number;
    labour: number;
    overhead: number;
    total: number;
    pending: number;
    units: number;
  };
  user: User;
  today: string;
  jobs: Job[];
  suppliers: SupplyReport | null;
  orders: Order[];
  stock: Stock[];
  designs: Design[];
  database: string;
};
export type Plan = {
  capacity: number;
  feasible: number;
  parts: (Stock & {
    required: number;
    short: number;
    per_unit: number;
    to_buy: number;
  })[];
};

export const money = (paise: number) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: paise % 100 ? 2 : 0,
    maximumFractionDigits: 2,
  }).format(paise / 100);
export const num = (n: number) => n.toLocaleString("en-IN");
export const day = (s: string) =>
  new Date(s.length === 10 ? s + "T12:00:00+05:30" : s).toLocaleDateString(
    "en-GB",
    {
      timeZone: "Asia/Kolkata",
      day: "numeric",
      month: "short",
      year: "numeric",
    },
  );
export const total = (o: Order, key: "units" | "received") =>
  o.lines.reduce((s, l) => s + l[key], 0);
export const remaining = (o: Order) => total(o, "units") - total(o, "received");
export const orderKey = (s: string) => s.toUpperCase().trim();
export const sum = (
  orders: Order[],
  key: "ordered_value" | "received_value" | "billed_value",
) => orders.reduce((s, o) => s + o[key], 0);

export async function api<T>(path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (tenant && !path.startsWith("auth/")) headers["X-Workspace"] = tenant;
  const r = await fetch(
    "/api/" + path,
    body === undefined
      ? { cache: "no-store", headers }
      : {
          method: "POST",
          headers: { ...headers, "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  if (!r.headers.get("content-type")?.includes("application/json")) {
    throw new Error(
      "The server did not return data. Refresh the workspace and check the server version.",
    );
  }
  const data = await r.json();
  if (
    (r.status === 401 && !path.startsWith("auth/")) ||
    data.detail === "Your active workspace changed. Reload this tab."
  )
    window.dispatchEvent(new Event("session-ended"));
  if (!r.ok)
    throw new Error(
      Array.isArray(data.detail)
        ? data.detail.map((e: { msg: string }) => e.msg).join(" ")
        : data.detail || "Request failed",
    );
  return data;
}
