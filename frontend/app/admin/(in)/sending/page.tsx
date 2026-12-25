"use client";
import Link from "@/components/link";
import { Confirm, Empty, ErrorNote, Head, Load, Status, Table } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { count, dateTime } from "@/lib/format";

export default function Sending() {
  const from = useApi("/admin/sending-health", 15000), { busy, error, run } = useAction();
  const n = (v: number) => <span className="fig">{count(v)}</span>;
  return <><Head title="Sending health" /><ErrorNote error={error} /><Load from={from}>{(d) => <>
    {d.paused.length > 0 && <section className="stack stack--tight"><h2>Paused because of bounces</h2><ul className="steps">{d.paused.map((b: any) => <li key={b.id}>
      <span><Link href={`/admin/customers/${b.business_id}`}>{b.business}</Link>, {count(b.size)} emails, {dateTime(b.at)}</span>
      <Confirm busy={busy} label="Resume" question="It will not pause again." yes="Resume sending" onYes={() => run(async () => { await api("POST", `/admin/batches/${b.id}/resume`); await from.reload(); })} /></li>)}</ul></section>}
    {d.accounts.length > 0 && <section className="stack stack--tight"><h2>Email accounts that need attention</h2><ul className="steps">{d.accounts.map((a: any) => <li key={a.id}>
      <span className="wrap"><Link href={`/admin/customers/${a.business_id}`}>{a.business}</Link>, {a.from_email}<span className="small muted"><br />{a.pause_reason ? `Paused: ${a.pause_reason}, until ${dateTime(a.paused_until)}` : a.detail}</span></span><Status of={a.status} /></li>)}</ul></section>}
    <section className="stack"><h2>By customer</h2>{d.businesses.length ? <Table caption="Emails by customer" rows={d.businesses} columns={[
      { label: "Business", main: true, cell: (r: any) => <Link href={`/admin/customers/${r.id}`}>{r.name}</Link> },
      { label: "Today", right: true, cell: (r: any) => <span className="fig">{count(r.today)} / {count(r.daily_limit)}</span> }, { label: "Waiting", right: true, cell: (r: any) => n(r.waiting) },
      { label: "Accepted", right: true, cell: (r: any) => n(r.accepted) }, { label: "Failed", right: true, cell: (r: any) => n(r.failed) },
      { label: "Unclear", right: true, cell: (r: any) => n(r.unknown) }, { label: "Bounced", right: true, cell: (r: any) => n(r.bounced) }]} /> : <Empty title="No emails sent yet" />}</section>
  </>}</Load></>;
}
