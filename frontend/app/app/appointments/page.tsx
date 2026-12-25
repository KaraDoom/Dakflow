"use client";
import Link from "@/components/link";
import { useEffect, useState } from "react";
import { Empty, Field, Head, Load, Pager, Status, Table, useQuery } from "@/components/ui";
import { useApi } from "@/lib/api";
import { when } from "@/lib/format";

const VIEWS = [["", "Coming up"], ["requests", "New time asked"], ["past", "Past"], ["cancelled", "Cancelled"]];

export default function Appointments() {
  const q = useQuery(), from = useApi(`/appointments?${q.string}`, 20000), [text, setText] = useState(q.get("q"));
  useEffect(() => { const t = setTimeout(() => { if (text !== q.get("q")) q.set({ q: text }); }, 350); return () => clearTimeout(t); }, [text]);
  return <>
    <Head title="Appointments"><Link className="btn" href="/app/appointments/settings">Booking settings</Link><Link className="btn" href="/app/appointments/upload">Upload CSV</Link><Link className="btn btn--main" href="/app/appointments/new">Add appointment</Link></Head>
    <div className="filters">
      <Field label="Search"><input type="search" name="q" placeholder="Client, email or phone" value={text} onChange={(e) => setText(e.target.value)} /></Field>
      <Field label="Show"><select value={q.get("view")} onChange={(e) => q.set({ view: e.target.value })}>{VIEWS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></Field>
    </div>
    <Load from={from}>{(d) => d.rows.length ? <><Table caption="Appointments" rows={d.rows} columns={[
      { label: "Time", main: true, cell: (r: any) => <><Link href={`/app/appointments/${r.id}`}>{when(r.starts_at, d.timezone)}</Link><span className="sub">{r.service}</span></> },
      { label: "Client", cell: (r: any) => <>{r.client_name}<span className="sub">{r.client_phone || r.client_email}</span></> },
      { label: "Booked by", cell: (r: any) => ({ link: "Client, with your link", form: "You", csv: "You, from a file" })[r.source as string] },
      { label: "State", cell: (r: any) => <><Status of={r.requested_start ? "request" : r.status} />{r.email_problem && <span className="sub">Client not emailed</span>}</> }]} /><Pager more={d.more} /></>
      : q.get("q") || q.get("view") ? <Empty title="Nothing here"><p className="muted">Try another search or view.</p></Empty>
      : <Empty title="No appointments coming up"><p className="muted">{d.has_services ? "Add one yourself, or share your booking link with clients." : "First add the services you offer and your working hours."}</p>
        <Link className="btn" href="/app/appointments/settings">{d.has_services ? "Get your booking link" : "Set up bookings"}</Link></Empty>}</Load>
  </>;
}
