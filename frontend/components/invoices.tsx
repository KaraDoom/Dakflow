"use client";
import Link from "@/components/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AccountField, useAccounts } from "@/components/send";
import { Button, Column, ErrorNote, Field, Status, Table } from "@/components/ui";
import { api, useAction, useApi, useKey } from "@/lib/api";
import { TaxSums } from "@/components/sheet";
import { count, date, fromPaise, lineTotal, money, symbol, today } from "@/lib/format";
import { placeOf, rate, STATE_LIST, workOut } from "@/lib/tax";

export type InvoiceRow = { id: string; number: string; status: string; payment_status: string; client_name: string; client_email: string; issue_date: string; due_date: string | null; total: string; currency: string; taken_down: boolean };

export function InvoiceTable({ rows, pick, short }: { rows: InvoiceRow[]; short?: boolean; pick?: { chosen: Set<string>; toggle: (id: string) => void } }) {
  const columns: Column<InvoiceRow>[] = [
    { label: "Invoice", main: true, cell: (r) => <><Link href={`/app/invoices/${r.id}`}>{r.number}</Link><span className="sub">{r.client_name}</span></> },
    ...(short ? [] : [{ label: "Date", cell: (r: InvoiceRow) => date(r.issue_date) }]),
    { label: "Status", cell: (r) => <Status of={r.payment_status === "paid" ? "paid" : r.status === "sent" ? "unpaid" : r.status} /> },
    { label: "Total", right: true, cell: (r) => <span className="fig">{money(r.total, r.currency)}</span> },
  ];
  if (pick) columns.unshift({ label: "Select", cell: (r) => sendable(r)
    ? <label className="check"><input type="checkbox" checked={pick.chosen.has(r.id)} onChange={() => pick.toggle(r.id)} /><span className="visually-hidden">Select {r.number}</span></label>
    : null });
  return <Table caption="Invoices" rows={rows} columns={columns} />;
}
export const sendable = (r: InvoiceRow) => (r.status === "draft" || r.status === "failed") && !r.taken_down;

/** Choose the email account, see what it will use, and send. */
export function SendPanel({ ids, resend, onSent, onCancel }: { ids: string[]; resend?: boolean; onSent: (queued: number) => void; onCancel?: () => void }) {
  const accounts = useAccounts(), account = accounts.chosen, usage = useApi("/usage");
  const [key, renew] = useKey(), { busy, error, run } = useAction();
  if (accounts.none) return <AccountField from={accounts} />;
  const left = usage.data?.usage.left, n = ids.length;
  const send = () => run(async () => {
    const r = await api("POST", "/invoices/send", { key, smtp_account_id: account, invoice_ids: ids });
    renew();
    onSent(r.queued);
  });
  return <section className="form" aria-label="Send">
    <ErrorNote error={error} />
    <AccountField from={accounts} />
    <p className="small muted">{resend ? "This sends the same invoice again and " : "This "}uses {count(n)} {n === 1 ? "email" : "emails"}{left !== undefined && `. You have ${count(left)} left`}.</p>
    <div className="row"><Button main busy={busy} disabled={!account || !n} onClick={send}>{resend ? "Send again" : n === 1 ? "Send invoice" : `Send ${count(n)} invoices`}</Button>
      {onCancel && <Button onClick={onCancel}>Go back</Button>}</div>
  </section>;
}

type Item = { description: string; quantity: string; unit_price: string; tax_rate: string; hsn: string };
const blank: Item = { description: "", quantity: "1", unit_price: "", tax_rate: "", hsn: "" };

/** `biz` is the answer of /settings: it has the currency, and which tax the business charges. */
export function InvoiceForm({ id, start, biz }: { id?: string; start?: any; biz: any }) {
  const router = useRouter(), { busy, error, run, clear } = useAction(), [key] = useKey();
  const [f, setF] = useState(() => ({ client_name: start?.client_name ?? "", client_email: start?.client_email ?? "", client_address: start?.client_address ?? "",
    issue_date: start?.issue_date ?? today(), due_date: start?.due_date ?? "", notes: start?.notes ?? "",
    client_tax_id: start?.client_tax_id ?? "", place_of_supply: start && start.place_of_supply !== start.client_tax_id?.slice(0, 2) ? start.place_of_supply : "", reverse_charge: start?.reverse_charge ?? false, prices_include_tax: start?.prices_include_tax ?? false }));
  const canGst = !!biz.gstin && biz.currency === "INR", [type, setType] = useState<string>(canGst ? start?.tax_type || biz.default_tax : "tax"), gst = type === "gst";
  const [items, setItems] = useState<Item[]>(start?.items.map((i: any) => ({ description: i.description, quantity: i.quantity.replace(/\.?0+$/, ""), unit_price: i.unit_price, tax_rate: i.tax_rate === "0" ? "" : i.tax_rate, hsn: i.hsn })) ?? [blank]);
  const on = (k: keyof typeof f) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const change = (n: number, k: keyof Item, v: string) => setItems(items.map((x, i) => i === n ? { ...x, [k]: v } : x));
  const sums = items.map((i) => lineTotal(i.quantity, i.unit_price));
  const result = workOut(biz, { ...f, tax_type: type, items }), taxed = items.some((i) => rate(i.tax_rate) !== 0n), cash = (v: string) => money(v, biz.currency);
  const choose = (v: string) => { setType(v); if (v === "gst") setItems(items.map((i) => biz.gst_rates.includes(i.tax_rate) ? i : { ...i, tax_rate: "" })); };
  const wrong = (k: string) => error?.field?.endsWith(k) ? error.message : undefined;
  const save = (e: React.FormEvent) => { e.preventDefault(); run(async () => {
    const invoice = { ...f, due_date: f.due_date || null, tax_type: type, items: items.map((i) => ({ hsn: gst ? i.hsn : "", tax_rate: i.tax_rate, description: i.description, quantity: i.quantity.trim(), unit_price: i.unit_price.trim() })) };
    const r = id ? (await api("PUT", `/invoices/${id}`, invoice), { id }) : await api("POST", "/invoices", { key, invoice });
    router.push(`/app/invoices/${r.id}`);
  }); };
  return <form className="stack" onSubmit={save} onChange={() => error && clear()} noValidate>
    <section className="form">
      <h2>Client</h2>
      <div className="two">
        <Field label="Name" error={wrong("client_name")}><input {...on("client_name")} autoComplete="off" /></Field>
        <Field label="Email" error={wrong("client_email")}><input {...on("client_email")} type="email" inputMode="email" autoComplete="off" /></Field>
      </div>
      <Field label="Address" optional><textarea {...on("client_address")} rows={2} /></Field>
      <div className="two">
        <Field label="Invoice date" error={wrong("issue_date")}><input {...on("issue_date")} type="date" /></Field>
        <Field label="Due date" optional error={wrong("due_date")}><input {...on("due_date")} type="date" /></Field>
      </div>
    </section>
    <section className="stack">
      <h2>Items</h2>
      {canGst && <div className="two"><Field label="Tax type" error={wrong("tax_type")}><select value={type} onChange={(e) => choose(e.target.value)}><option value="tax">{biz.tax_name}</option><option value="gst">GST (CGST, SGST or IGST)</option></select></Field></div>}
      <div className={`items${gst ? " items--gst" : ""}`}>{items.map((item, n) => <div className="item" key={n} role="group" aria-label={`Item ${n + 1}`}>
        <Field label="Description" error={wrong(`items.${n}.description`)}><input value={item.description} onChange={(e) => change(n, "description", e.target.value)} /></Field>
        <Field label="Quantity" error={wrong(`items.${n}.quantity`)}><input inputMode="decimal" value={item.quantity} onChange={(e) => change(n, "quantity", e.target.value)} /></Field>
        {gst && <Field label="HSN/SAC" error={wrong(`items.${n}.hsn`)}><input inputMode="numeric" value={item.hsn} onChange={(e) => change(n, "hsn", e.target.value)} /></Field>}
        <Field label={`Price (${symbol(biz.currency).trim()})`} error={wrong(`items.${n}.unit_price`)}><input inputMode="decimal" value={item.unit_price} onChange={(e) => change(n, "unit_price", e.target.value)} /></Field>
        <Field label="Tax (%)" error={wrong(`items.${n}.tax_rate`)}>{gst
          ? <select value={item.tax_rate} onChange={(e) => change(n, "tax_rate", e.target.value)}><option value="">0</option>{biz.gst_rates.filter((r: string) => r !== "0").map((r: string) => <option key={r}>{r}</option>)}</select>
          : <input inputMode="decimal" placeholder="0" value={item.tax_rate} onChange={(e) => change(n, "tax_rate", e.target.value)} />}</Field>
        <span className="item__sum fig" aria-label="Amount">{sums[n] === null ? "" : cash(fromPaise(sums[n]!))}</span>
        <Button aria-label={`Remove item ${n + 1}`} disabled={items.length === 1} onClick={() => setItems(items.filter((_, i) => i !== n))}>
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" /></svg></Button>
      </div>)}</div>
      <div className="row row--between"><Button disabled={items.length >= 100} onClick={() => setItems([...items, blank])}>Add item</Button>
        <div className="stack stack--tight">{result.tax && <TaxSums tax={result.tax} currency={biz.currency} />}
          <p className="sheet__total"><span>Total</span><span aria-live="polite">{cash(result.total)}</span></p></div></div>
    </section>
    {taxed && <section className="form">
      <h2>Tax details</h2>
      <div className="two">
        <Field label="Tax is" error={wrong("prices_include_tax")}><select value={f.prices_include_tax ? "in" : "on"} onChange={(e) => setF({ ...f, prices_include_tax: e.target.value === "in" })}><option value="on">Added to the amounts above</option><option value="in">Already in the amounts above</option></select></Field>
        <Field label={gst ? "Client GSTIN" : "Client tax number"} optional error={wrong("client_tax_id")}><input {...on("client_tax_id")} autoComplete="off" autoCapitalize="characters" /></Field>
      </div>
      {gst && <><Field label="Place of supply" error={wrong("place_of_supply")} help={placeOf(f) ? placeOf(f) === biz.state_code ? "Your own state, so CGST and SGST apply." : "Another state, so IGST applies." : "The state where the client gets the goods or service."}>
          <select value={placeOf(f)} onChange={(e) => setF({ ...f, place_of_supply: e.target.value })}><option value="">Choose a state</option>{STATE_LIST.map(([code, name]) => <option key={code} value={code}>{name}</option>)}</select></Field>
        <label className="check"><input type="checkbox" checked={f.reverse_charge} onChange={(e) => setF({ ...f, reverse_charge: e.target.checked })} /><span>Reverse charge: the client pays the tax to the government, so it is not added to the total.</span></label></>}
    </section>}
    <section className="form"><Field label="Notes" optional help="Shown at the bottom of the invoice."><textarea {...on("notes")} /></Field></section>
    <ErrorNote error={error} />
    <div className="row"><Button main type="submit" busy={busy}>{id ? "Save changes" : "Save and review"}</Button><span className="small muted">Nothing is sent yet.</span></div>
  </form>;
}
