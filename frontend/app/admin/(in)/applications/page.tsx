"use client";
import Link from "next/link";
import { useState } from "react";
import { Button, Empty, ErrorNote, Field, Head, Load, Pager, Status, useQuery } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { dateTime } from "@/lib/format";

export default function Applications() {
  const q = useQuery(), from = useApi(`/admin/applications?${q.string}`);
  return <><Head title="Applications" sub="Talk to the business, confirm the payment, and then create the customer." />
    <div className="filters"><Field label="Show"><select value={q.get("status")} onChange={(e) => q.set({ status: e.target.value })}>
      <option value="">All</option><option value="new">New</option><option value="contacted">Contacted</option><option value="approved">Approved</option><option value="rejected">Rejected</option></select></Field></div>
    <Load from={from}>{(d) => d.rows.length ? <>{d.rows.map((a: any) => <Row key={a.id} a={a} reload={from.reload} />)}<Pager more={d.more} /></> : <Empty title="No applications here" />}</Load></>;
}

function Row({ a, reload }: { a: any; reload: () => void }) {
  const [notes, setNotes] = useState(a.notes), { busy, error, run } = useAction();
  const save = (status: string) => run(async () => { await api("PUT", `/admin/applications/${a.id}`, { status, notes }); reload(); });
  const done = a.status === "approved";
  return <section className="section">
    <div className="row row--between"><div><h2>{a.business_name}</h2><p className="small muted">{dateTime(a.created_at)}</p></div><Status of={a.status} /></div>
    <p className="wrap">{a.about}</p>
    <dl className="facts">{[["Contact", a.contact_name], ["Email", a.email], ["Phone", a.phone], ["City", a.city], ["Website", a.website], ["Email provider", a.email_provider], ["Plan", a.plan_code]]
      .filter(([, v]) => v).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
      <div><dt>Registered for tax</dt><dd>{a.gst_registered ? "Yes" : "No"}</dd></div></dl>
    <div className="form"><Field label="Your notes" optional><textarea value={notes} rows={2} onChange={(e) => setNotes(e.target.value)} /></Field><ErrorNote error={error} />
      <div className="row">{!done && <Link className="btn btn--main" href={`/admin/customers/new?application=${a.id}`}>Create customer</Link>}
        <Button busy={busy} onClick={() => save(done ? "new" : a.status)}>Save notes</Button>
        {!done && a.status !== "contacted" && <Button busy={busy} onClick={() => save("contacted")}>Mark contacted</Button>}
        {!done && a.status !== "rejected" && <Button danger busy={busy} onClick={() => save("rejected")}>Reject</Button>}
        <Link className="btn" href={`/admin/email?to=${encodeURIComponent(a.email)}`}>Write email</Link>
        {done && <Link className="btn" href={`/admin/customers/${a.business_id}`}>Open customer</Link>}</div></div>
  </section>;
}
