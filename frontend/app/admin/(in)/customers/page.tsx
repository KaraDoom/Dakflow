"use client";
import Link from "@/components/link";
import { useEffect, useState } from "react";
import { Empty, Field, Head, Load, Pager, Status, Table, useQuery } from "@/components/ui";
import { useApi } from "@/lib/api";
import { count, date } from "@/lib/format";

export default function Customers() {
  const q = useQuery(), from = useApi(`/admin/customers?${q.string}`), [text, setText] = useState(q.get("q"));
  useEffect(() => { const t = setTimeout(() => { if (text !== q.get("q")) q.set({ q: text }); }, 350); return () => clearTimeout(t); }, [text]);
  return <><Head title="Customers"><Link className="btn btn--main" href="/admin/customers/new">Create customer</Link></Head>
    <div className="filters"><Field label="Search"><input type="search" placeholder="Name or email" value={text} onChange={(e) => setText(e.target.value)} /></Field></div>
    <Load from={from}>{(d) => d.rows.length ? <><Table caption="Customers" rows={d.rows} columns={[
      { label: "Business", main: true, cell: (r: any) => <><Link href={`/admin/customers/${r.id}`}>{r.name}</Link><span className="sub">{r.email}</span></> },
      { label: "Account", cell: (r: any) => r.status === "active" && !r.signed_up ? <Status of="waiting" word="Password not set" /> : <Status of={r.status} /> },
      { label: "Plan", cell: (r: any) => r.plan ? <>{r.plan}<span className="sub">until {date(r.plan_ends_at)}</span></> : <Status of="warn" word="No active plan" /> },
      { label: "Daily limit", right: true, cell: (r: any) => <span className="fig">{count(r.daily_limit)}</span> }]} /><Pager more={d.more} /></>
      : <Empty title={q.get("q") ? "No customer matches" : "No customers yet"} />}</Load></>;
}
