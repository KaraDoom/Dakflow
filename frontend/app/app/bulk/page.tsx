"use client";
import Link from "next/link";
import { Empty, Head, Load, Pager, Table, useQuery } from "@/components/ui";
import { useApi } from "@/lib/api";
import { count, dateTime } from "@/lib/format";

const WAYS = [
  ["appointments", "Appointments", "Upload a file with one appointment on each row. Each client gets a calendar invite (.ics) and a reminder.", "/app/appointments/upload", "Upload appointments"],
  ["invitations", "Event invitations", "Invite many people to one event. Each email has the calendar file (.ics) and a button to reply.", "/app/invitations/new", "Create invitation"],
  ["invoices", "Invoices", "Upload a file with one invoice on each row. Each client gets their own PDF.", "/app/invoices/upload", "Upload invoices"],
] as const;

export default function Bulk() {
  const q = useQuery(), from = useApi(`/mailings?p=${q.page}`, 15000), me = useApi("/me"), off: string[] = me.data?.features_off ?? [];
  return <><Head title="Bulk sending" sub="Send to many people at once. Everyone gets their own email."><Link className="btn btn--main" href="/app/bulk/new">Write to many people</Link></Head>
    <section className="stack stack--tight"><h2>Other ways to send in bulk</h2>
      <ul className="steps">{WAYS.filter(([f]) => !off.includes(f)).map(([f, name, text, href, action]) => <li key={f}><span>{name}<span className="sub">{text}</span></span><Link className="btn" href={href}>{action}</Link></li>)}</ul></section>
    <section className="stack"><h2>Your bulk emails</h2>
      <Load from={from}>{(d) => d.rows.length ? <><Table caption="Bulk emails" rows={d.rows} columns={[
        { label: "Email", main: true, cell: (r: any) => <><Link href={`/app/bulk/${r.id}`}>{r.subject}</Link><span className="sub">{dateTime(r.at)}</span></> },
        { label: "Accepted by server", cell: (r: any) => <span className="fig">{count(r.counts.accepted)}</span> }, { label: "Waiting", cell: (r: any) => <span className="fig">{count(r.counts.waiting)}</span> },
        { label: "Problems", cell: (r: any) => <span className="fig">{count(r.counts.failed + r.counts.bounced)}</span> }]} /><Pager more={d.more} /></>
        : <Empty title="No bulk emails yet"><p className="muted">Write one email, add the addresses, and send it to all of them.</p></Empty>}</Load></section></>;
}
