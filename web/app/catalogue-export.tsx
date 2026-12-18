import { useState } from "react";
import { Download } from "lucide-react";
import { num, type Product, type Workspace } from "./data";
import { Dialog } from "./dialog";

// Keep each download within both limits enforced by the catalogue importer.
// Select fields explicitly so that balances and costs cannot follow a product.
function catalogueFiles(products: Product[]) {
  const encoder = new TextEncoder();
  const parts: string[][] = [];
  let rows: string[] = [];
  let bytes = 2; // JSON array brackets
  for (const p of products) {
    const row = JSON.stringify({
      sku: p.sku, name: p.name, kind: p.kind, unit: p.unit,
      category: p.category, description: p.description, minimum: p.minimum,
      ...(p.kind === "Finished" && { price_inr: ((p.price ?? 0) / 100).toFixed(2) }),
    });
    const size = encoder.encode(row).length;
    if (rows.length && (rows.length >= 500 || bytes + 1 + size > 500_000)) {
      parts.push(rows);
      rows = [];
      bytes = 2;
    }
    bytes += size + (rows.length ? 1 : 0);
    rows.push(row);
  }
  if (rows.length) parts.push(rows);
  return parts;
}

export function CatalogueExport({ data }: { data: Workspace }) {
  const [open, setOpen] = useState(false);
  const files = open ? catalogueFiles(data.products) : [];
  return <>
    <button disabled={!data.products.length} onClick={() => setOpen(true)}>
      <Download /> Export catalogue
    </button>
    {open && <Dialog title="Export catalogue" close={() => setOpen(false)}>
      <div className="stack commerce">
        <section className="sale-entry">
          <strong>{data.user.company}</strong>
          <p>Includes all {num(data.products.length)} products, even those hidden by filters.
            Each file contains product details, minimum quantities and selling prices.</p>
        </section>
        <p>Upload each JSON file in the destination company. Opening stock starts at zero.
          Costs, orders and contacts stay in this company.</p>
        {files.map((rows, i) => (
          <a className="link" key={i}
            href={"data:application/json;charset=utf-8," + encodeURIComponent("[" + rows.join(",") + "]")}
            download={"enterpriseos-products-" + (i + 1) + ".json"}>
            <Download /> Download JSON{files.length > 1 && " " + (i + 1) + " of " + files.length}
            {" · "}{num(rows.length)} {rows.length === 1 ? "product" : "products"}
          </a>
        ))}
        <footer><button onClick={() => setOpen(false)}>Done</button></footer>
      </div>
    </Dialog>}
  </>;
}
