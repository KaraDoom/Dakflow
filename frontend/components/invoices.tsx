"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AccountField, useAccounts } from "@/components/send";
import { Button, Column, ErrorNote, Field, Status, Table } from "@/components/ui";
import { api, useAction, useApi, useKey } from "@/lib/api";
import { ItemFields, TaxFields, useItems } from "@/components/items";
import { count, date, money, today } from "@/lib/format";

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
    <AccountField from={accounts} emails={n} />
    <p className="small muted">{resend ? "This sends the same invoice again and " : "This "}uses {count(n)} {n === 1 ? "email" : "emails"}{left !== undefined && `. You have ${count(left)} left`}.</p>
    <div className="row"><Button main busy={busy} disabled={!account || !n} onClick={send}>{resend ? "Send again" : n === 1 ? "Send invoice" : `Send ${count(n)} invoices`}</Button>
      {onCancel && <Button onClick={onCancel}>Go back</Button>}</div>
  </section>;
}

/** `biz` is the answer of /settings: it has the currency, and which tax the business charges. */
export function InvoiceForm({ id, start, biz }: { id?: string; start?: any; biz: any }) {
  const router = useRouter(), { busy, error, run, clear } = useAction(), [key] = useKey();
  const [f, setF] = useState(() => ({ client_name: start?.client_name ?? "", client_email: start?.client_email ?? "", client_address: start?.client_address ?? "",
    issue_date: start?.issue_date ?? today(), due_date: start?.due_date ?? "", notes: start?.notes ?? "" })), items = useItems(biz, start);
  const on = (k: keyof typeof f) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const wrong = (k: string) => error?.field?.endsWith(k) ? error.message : undefined;
  const save = (e: React.FormEvent) => { e.preventDefault(); run(async () => {
    const invoice = { ...f, ...items.body, due_date: f.due_date || null };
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
    <ItemFields of={items} wrong={wrong} />
    <TaxFields of={items} wrong={wrong} />
    <section className="form"><Field label="Notes" optional help="Shown at the bottom of the invoice."><textarea {...on("notes")} /></Field></section>
    <ErrorNote error={error} />
    <div className="row"><Button main type="submit" busy={busy}>{id ? "Save changes" : "Save and review"}</Button><span className="small muted">Nothing is sent yet.</span></div>
  </form>;
}
