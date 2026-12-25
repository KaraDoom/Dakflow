"use client";
import Link from "@/components/link";
import { Empty, Head, Load, Pager, Table, useQuery } from "@/components/ui";
import { useApi } from "@/lib/api";
import { dateTime } from "@/lib/format";

const WHO: Record<string, string> = { admin: "You", customer: "Customer", system: "DakFlow", visitor: "Visitor" };

export default function Activity() {
  const q = useQuery(), from = useApi(`/admin/activity?p=${q.page}`);
  return <><Head title="Activity log" sub="This record cannot be edited or deleted." /><Load from={from}>{(d) => d.rows.length ? <><Table caption="Activity" rows={d.rows} columns={[
    { label: "What", main: true, cell: (r: any) => <>{r.action}{r.detail && <span className="sub">{r.detail}</span>}</> }, { label: "Who", cell: (r: any) => WHO[r.actor] },
    { label: "Customer", cell: (r: any) => r.business && <Link href={`/admin/customers/${r.business_id}`}>{r.business}</Link> }, { label: "When", cell: (r: any) => dateTime(r.at) }]} /><Pager more={d.more} /></>
    : <Empty title="Nothing yet" />}</Load></>;
}
