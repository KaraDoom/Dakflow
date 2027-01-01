import { date, money, quantity } from "@/lib/format";
import type { Tax } from "@/lib/tax";

export type SheetData = {
  number: string; issue_date: string; due_date: string; notes: string; total: string; paid?: boolean; currency?: string; tax?: Tax | null;
  business: { name: string; address: string; email: string; phone: string; logo?: string };
  client: { name: string; address: string };
  items: { description: string; quantity: string; unit_price: string; amount: string }[];
};

export function InvoiceSheet({ inv, main, children }: { inv: SheetData; main?: boolean; children?: React.ReactNode }) {
  const Title = main ? "h1" : "p", t = inv.tax, gst = t?.kind === "gst", name = t?.title ?? "Invoice";
  const ids = (label?: string, id?: string) => id ? `${label}: ${id}` : "";
  return <div className="sheet-box"><article className="sheet" aria-label={`${name} ${inv.number}`}>
    <div className="sheet__top">
      <div>
        {inv.business.logo && <img className="sheet__logo" src={inv.business.logo} alt="" />}
        <p className="sheet__name">{inv.business.name}</p>
        <p className="sheet__addr">{[inv.business.address, inv.business.phone, inv.business.email, ids(t?.id_label, t?.seller_id), t?.seller_state && `State: ${t.seller_state}`].filter(Boolean).join("\n")}</p>
      </div>
      <div><Title className="sheet__title">{name}</Title><p className="fig">{inv.number}</p></div>
    </div>
    <dl className="facts">
      <div><dt>Billed to</dt><dd>{inv.client.name}</dd><dd className="sheet__addr">{[inv.client.address, ids(t?.id_label, t?.client_id)].filter(Boolean).join("\n")}</dd></div>
      <div><dt>Issued</dt><dd>{date(inv.issue_date)}</dd></div>
      {inv.due_date && <div><dt>Due</dt><dd>{date(inv.due_date)}</dd></div>}
      {gst && <><div><dt>Place of supply</dt><dd>{t.place_of_supply}</dd></div><div><dt>Reverse charge</dt><dd>{t.reverse_charge ? "Yes" : "No"}</dd></div></>}
    </dl>
    <SheetItems of={inv} />
    {inv.paid && <p className="sheet__paid">Paid</p>}
    {children}
    {inv.notes && <p className="sheet__addr">{inv.notes}</p>}
  </article></div>;
}

/** Every item with its tax, and the total. An invoice and a proposal show the same table. */
export function SheetItems({ of: x }: { of: Pick<SheetData, "items" | "total" | "currency" | "tax"> }) {
  const t = x.tax, gst = t?.kind === "gst", cash = (v: string) => money(v, x.currency);
  const before = gst ? "Taxable value" : "Before tax", priced = t?.prices_include_tax ? "Price with tax" : "Price";
  return <>
    <table className={`table table--stack${t ? " table--tax" : ""}`}>
    <caption className="visually-hidden">Items</caption>
    <thead><tr><th scope="col">Description</th>{gst && <th scope="col">HSN/SAC</th>}<th scope="col" className="r">Quantity</th><th scope="col" className="r">{priced}</th>
      {t ? <><th scope="col" className="r">{before}</th>{t.parts.map((p) => <th key={p.name} scope="col" className="r">{p.name}</th>)}</> : <th scope="col" className="r">Amount</th>}</tr></thead>
    <tbody>{x.items.map((i, n) => <tr key={n}>
      <td className="main-cell">{i.description}</td>{gst && <td data-label="HSN/SAC" className="fig">{t.items[n].hsn}</td>}<td data-label="Quantity" className="r fig">{quantity(i.quantity)}</td>
      <td data-label={priced} className="r fig">{cash(i.unit_price)}</td>
      {t ? <><td data-label={before} className="r fig">{cash(t.items[n].taxable)}</td>{t.items[n].parts.map((p, k) => <td key={k} data-label={t.parts[k].name} className="r fig"><span>{cash(p.amount)} <span className="rate">{p.rate}%</span></span></td>)}</>
        : <td data-label="Amount" className="r fig">{cash(i.amount)}</td>}
    </tr>)}</tbody>
  </table>
  <div className="stack stack--tight">{t && <TaxSums tax={t} currency={x.currency} />}
    <p className="sheet__total"><span>Total</span><span>{cash(x.total)}</span></p>
    {t?.reverse_charge && <p className="small muted">Tax of {cash(t.tax)} is payable by the client under reverse charge.</p>}</div>
  </>;
}

/** The lines above the total: the amount before tax, and each tax. */
export function TaxSums({ tax: t, currency }: { tax: Tax; currency?: string }) {
  return <dl className="sums">
    <div><dt>{t.kind === "gst" ? "Taxable value" : "Before tax"}</dt><dd className="fig">{money(t.taxable, currency)}</dd></div>
    {t.parts.map((p) => <div key={p.name}><dt>{p.name}{t.reverse_charge && " (not added)"}</dt><dd className="fig">{money(p.amount, currency)}</dd></div>)}</dl>;
}
