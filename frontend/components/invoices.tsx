"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, Column, ErrorNote, Field, Note, Status, Table } from "@/components/ui";
import { api, useAction, useApi, useKey } from "@/lib/api";
import { count, date, fromPaise, lineTotal, money, today } from "@/lib/format";

export type InvoiceRow = { id: string; number: string; status: string; payment_status: string; client_name: string; client_email: string; issue_date: string; due_date: string | null; total: string; taken_down: boolean };

export function InvoiceTable({ rows, pick }: { rows: InvoiceRow[]; pick?: { chosen: Set<string>; toggle: (id: string) => void } }) {
  const columns: Column<InvoiceRow>[] = [
    { label: "Invoice", main: true, cell: (r) => <><Link href={`/app/invoices/${r.id}`}>{r.number}</Link><span className="sub">{r.client_name}</span></> },
    { label: "Date", cell: (r) => date(r.issue_date) },
    { label: "Email", cell: (r) => <Status of={r.status} /> },
    { label: "Payment", cell: (r) => r.status === "draft" ? <span className="muted">Not sent yet</span> : <Status of={r.payment_status} /> },
    { label: "Total", right: true, cell: (r) => <span className="fig">{money(r.total)}</span> },
  ];
  if (pick) columns.unshift({ label: "Select", cell: (r) => sendable(r)
    ? <label className="check"><input type="checkbox" checked={pick.chosen.has(r.id)} onChange={() => pick.toggle(r.id)} /><span className="visually-hidden">Select {r.number}</span></label>
    : <span className="muted small">Not possible</span> });
  return <Table caption="Invoices" rows={rows} columns={columns} />;
}
export const sendable = (r: InvoiceRow) => (r.status === "draft" || r.status === "failed") && !r.taken_down;

/** Choose the email account, see what it will use, and send. */
export function SendPanel({ ids, resend, onSent, onCancel }: { ids: string[]; resend?: boolean; onSent: (queued: number) => void; onCancel?: () => void }) {
  const accounts = useApi<any[]>("/smtp"), usage = useApi("/usage");
  const [account, setAccount] = useState(""), [key, renew] = useKey(), { busy, error, run } = useAction();
  const ready = accounts.data?.filter((a) => a.status === "ok") ?? [];
  useEffect(() => { if (ready.length === 1) setAccount(ready[0].id); }, [accounts.data]);
  if (accounts.data && !ready.length) return <Note kind="warn"><span>Connect and test an email account before you send.</span><Link href="/app/email-accounts">Email accounts</Link></Note>;
  const left = usage.data?.usage.left, n = ids.length;
  const send = () => run(async () => {
    const r = await api("POST", "/invoices/send", { key, smtp_account_id: account, invoice_ids: ids });
    renew();
    onSent(r.queued);
  });
  return <section className="form" aria-label="Send">
    <ErrorNote error={error} />
    <Field label="Send from" help="DakFlow never switches to another account by itself.">
      <select value={account} onChange={(e) => setAccount(e.target.value)}>
        <option value="">Choose an email account</option>
        {ready.map((a) => <option key={a.id} value={a.id}>{a.label} ({a.from_email})</option>)}
      </select>
    </Field>
    <p className="small muted">{resend ? "This sends the same invoice again and " : "This "}uses {count(n)} {n === 1 ? "email" : "emails"}{left !== undefined && `. You have ${count(left)} left`}.</p>
    <div className="row"><Button main busy={busy} disabled={!account || !n} onClick={send}>{resend ? "Send again" : n === 1 ? "Send invoice" : `Send ${count(n)} invoices`}</Button>
      {onCancel && <Button onClick={onCancel}>Go back</Button>}</div>
  </section>;
}

type Item = { description: string; quantity: string; unit_price: string };
const blank: Item = { description: "", quantity: "1", unit_price: "" };

export function InvoiceForm({ id, start }: { id?: string; start?: any }) {
  const router = useRouter(), { busy, error, run, clear } = useAction(), [key] = useKey();
  const [f, setF] = useState(() => ({ client_name: start?.client_name ?? "", client_email: start?.client_email ?? "", client_address: start?.client_address ?? "",
    issue_date: start?.issue_date ?? today(), due_date: start?.due_date ?? "", notes: start?.notes ?? "" }));
  const [items, setItems] = useState<Item[]>(start?.items.map((i: any) => ({ description: i.description, quantity: i.quantity.replace(/\.?0+$/, ""), unit_price: i.unit_price })) ?? [blank]);
  const on = (k: keyof typeof f) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const change = (n: number, k: keyof Item, v: string) => setItems(items.map((x, i) => i === n ? { ...x, [k]: v } : x));
  const sums = items.map((i) => lineTotal(i.quantity, i.unit_price));
  const total = sums.reduce<bigint>((a, b) => a + (b ?? 0n), 0n);
  const wrong = (k: string) => error?.field?.endsWith(k) ? error.message : undefined;
  const save = (e: React.FormEvent) => { e.preventDefault(); run(async () => {
    const invoice = { ...f, due_date: f.due_date || null, items: items.map((i) => ({ description: i.description, quantity: i.quantity.trim(), unit_price: i.unit_price.trim() })) };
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
      <div className="items">{items.map((item, n) => <div className="item" key={n} role="group" aria-label={`Item ${n + 1}`}>
        <Field label="Description" error={wrong(`items.${n}.description`)}><input value={item.description} onChange={(e) => change(n, "description", e.target.value)} /></Field>
        <Field label="Quantity" error={wrong(`items.${n}.quantity`)}><input inputMode="decimal" value={item.quantity} onChange={(e) => change(n, "quantity", e.target.value)} /></Field>
        <Field label="Price (₹)" error={wrong(`items.${n}.unit_price`)}><input inputMode="decimal" value={item.unit_price} onChange={(e) => change(n, "unit_price", e.target.value)} /></Field>
        <span className="item__sum fig" aria-label="Amount">{sums[n] === null ? "" : money(fromPaise(sums[n]!))}</span>
        <Button aria-label={`Remove item ${n + 1}`} disabled={items.length === 1} onClick={() => setItems(items.filter((_, i) => i !== n))}>
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" /></svg></Button>
      </div>)}</div>
      <div className="row row--between"><Button disabled={items.length >= 100} onClick={() => setItems([...items, blank])}>Add item</Button>
        <p className="sheet__total"><span>Total</span><span aria-live="polite">{money(fromPaise(total))}</span></p></div>
    </section>
    <section className="form"><Field label="Notes" optional help="Shown at the bottom of the invoice."><textarea {...on("notes")} /></Field></section>
    <ErrorNote error={error} />
    <div className="row"><Button main type="submit" busy={busy}>{id ? "Save changes" : "Save and review"}</Button><span className="small muted">Nothing is sent yet.</span></div>
  </form>;
}
