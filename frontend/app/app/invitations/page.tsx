"use client";
import Link from "next/link";
import { Empty, Head, Load, Pager, Status, Table, useQuery } from "@/components/ui";
import { useApi } from "@/lib/api";
import { count, when } from "@/lib/format";

export default function Invitations() {
  const q = useQuery(), from = useApi(`/invitations?p=${q.page}`, 30000);
  return <><Head title="Invitations"><Link className="btn btn--main" href="/app/invitations/new">Create invitation</Link></Head>
    <Load from={from}>{(d) => d.rows.length ? <><Table caption="Invitations" rows={d.rows} columns={[
      { label: "Event", main: true, cell: (r: any) => <><Link href={`/app/invitations/${r.id}`}>{r.title}</Link><span className="sub">{when(r.starts_at, r.timezone)}</span></> },
      { label: "People coming", cell: (r: any) => <span className="fig">{count(r.totals.coming)}{r.capacity ? ` of ${count(r.capacity)}` : ""}</span> },
      { label: "Maybe", cell: (r: any) => <span className="fig">{count(r.totals.maybe)}</span> }, { label: "No", cell: (r: any) => <span className="fig">{count(r.totals.no)}</span> },
      { label: "Replies", cell: (r: any) => <Status of={r.cancelled ? "cancelled" : r.rsvp_open && !r.past ? "active" : "closed"} word={r.cancelled ? undefined : r.past ? "Event over" : r.rsvp_open ? "Open" : undefined} /> }]} /><Pager more={d.more} /></>
      : <Empty title="No invitations yet"><p className="muted">Create one, share its link, and see who is coming.</p></Empty>}</Load></>;
}
