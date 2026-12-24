import { date, money, quantity } from "@/lib/format";

export type SheetData = {
  number: string; issue_date: string; due_date: string; notes: string; total: string; paid?: boolean;
  business: { name: string; address: string; email: string; phone: string; logo?: string };
  client: { name: string; address: string };
  items: { description: string; quantity: string; unit_price: string; amount: string }[];
};

export function InvoiceSheet({ inv, main, children }: { inv: SheetData; main?: boolean; children?: React.ReactNode }) {
  const Title = main ? "h1" : "p";
  return <div className="sheet-box"><article className="sheet" aria-label={`Invoice ${inv.number}`}>
    <div className="sheet__top">
      <div>
        {inv.business.logo && <img className="sheet__logo" src={inv.business.logo} alt="" />}
        <p className="sheet__name">{inv.business.name}</p>
        <p className="sheet__addr">{[inv.business.address, inv.business.phone, inv.business.email].filter(Boolean).join("\n")}</p>
      </div>
      <div><Title className="sheet__title">Invoice</Title><p className="fig">{inv.number}</p></div>
    </div>
    <dl className="facts">
      <div><dt>Billed to</dt><dd>{inv.client.name}</dd><dd className="sheet__addr">{inv.client.address}</dd></div>
      <div><dt>Issued</dt><dd>{date(inv.issue_date)}</dd></div>
      {inv.due_date && <div><dt>Due</dt><dd>{date(inv.due_date)}</dd></div>}
    </dl>
    <table className="table table--stack">
      <caption className="visually-hidden">Items</caption>
      <thead><tr><th scope="col">Description</th><th scope="col" className="r">Quantity</th><th scope="col" className="r">Price</th><th scope="col" className="r">Amount</th></tr></thead>
      <tbody>{inv.items.map((i, n) => <tr key={n}>
        <td className="main-cell">{i.description}</td><td data-label="Quantity" className="r fig">{quantity(i.quantity)}</td>
        <td data-label="Price" className="r fig">{money(i.unit_price)}</td><td data-label="Amount" className="r fig">{money(i.amount)}</td>
      </tr>)}</tbody>
    </table>
    <p className="sheet__total"><span>Total</span><span>{money(inv.total)}</span></p>
    {inv.paid && <p className="sheet__paid">Paid</p>}
    {children}
    {inv.notes && <p className="sheet__addr">{inv.notes}</p>}
  </article></div>;
}
