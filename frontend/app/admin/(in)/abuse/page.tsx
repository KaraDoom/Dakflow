"use client";
import Link from "@/components/link";
import { Button, Confirm, Empty, ErrorNote, Field, Head, Load, Pager, Status, useQuery } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { REASONS } from "@/lib/reasons";

export default function Abuse() {
  const q = useQuery(), from = useApi(`/admin/abuse?status=${q.get("status") || "open"}&p=${q.page}`), { busy, error, run } = useAction();
  const act = (path: string, body?: any) => run(async () => { await api("POST", path, body); await from.reload(); });
  return <><Head title="Abuse reports" /><ErrorNote error={error} />
    <div className="filters"><Field label="Show"><select value={q.get("status") || "open"} onChange={(e) => q.set({ status: e.target.value })}><option value="open">Open</option><option value="closed">Closed</option></select></Field></div>
    <Load from={from}>{(d) => d.rows.length ? <>{d.rows.map((r: any) => <section className="section" key={r.id}>
      <div className="row row--between"><h2>{REASONS[r.reason]}</h2><Status of={r.status} /></div>
      {r.details && <p className="wrap">{r.details}</p>}
      <dl className="facts"><div><dt>{{ proposal: "Proposal", invoice: "Invoice", appointment: "Appointment", invitation: "Invitation", booking: "Booking page" }[r.page_kind as string] ?? "Page"}</dt><dd className="small">{r.page_url}</dd></div>
        <div><dt>Customer</dt><dd>{r.business ? <Link href={`/admin/customers/${r.business_id}`}>{r.business}</Link> : "Not found"}</dd></div>
        <div><dt>Reported</dt><dd>{dateTime(r.at)}</dd></div>{r.reporter_email && <div><dt>Reporter</dt><dd>{r.reporter_email}</dd></div>}</dl>
      <div className="row">{r.take_down_url && (r.taken_down ? <Button busy={busy} onClick={() => act(r.take_down_url, { down: false })}>Put the page back</Button>
        : <Confirm danger busy={busy} label="Take down page" question="Nobody will be able to open it." yes="Take down" onYes={() => act(r.take_down_url, { down: true })} />)}
        {r.status === "open" && <Button busy={busy} onClick={() => act(`/admin/abuse/${r.id}/close`)}>Close report</Button>}</div></section>)}<Pager more={d.more} /></>
      : <Empty title="No reports here" />}</Load></>;
}
