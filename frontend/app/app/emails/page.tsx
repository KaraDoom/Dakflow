"use client";
import Link from "@/components/link";
import { emailName, emailPage, EmailResult } from "@/components/emails";
import { Confirm, Empty, ErrorNote, Field, Head, Load, Pager, Table, useQuery } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { count } from "@/lib/format";

const FILTERS = [["", "All emails"], ["queued", "Queued"], ["accepted", "Accepted by server"], ["failed", "Failed"], ["bounced", "Bounced"], ["unknown", "Unclear"], ["cancelled", "Cancelled"]];

export default function Emails() {
  const q = useQuery(), from = useApi(`/emails?${q.string}`, 8000), { error, run, busy } = useAction();
  const cancel = (id: string) => run(async () => { await api("POST", `/batches/${id}/cancel`); await from.reload(); });
  return <>
    <Head title="Email activity" sub="“Accepted by server” means your email provider took the email. It does not prove that it reached the inbox." />
    <ErrorNote error={error} />
    <Load from={from}>{(d) => <>
      {d.batches.length > 0 && <section className="stack stack--tight"><h2>Waiting to send</h2><ul className="steps">{d.batches.map((b: any) => <li key={b.id}>
        <span>{b.paused ? <strong>Paused, too many bounced. </strong> : null}{count(b.waiting)} of {count(b.size)} waiting on {b.account}</span>
        <Confirm danger busy={busy} label="Cancel the rest" question={`Cancel ${count(b.waiting)} emails?`} yes="Cancel them" onYes={() => cancel(b.id)} /></li>)}</ul></section>}
      <div className="filters"><Field label="Show"><select value={q.get("status")} onChange={(e) => q.set({ status: e.target.value })}>{FILTERS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></Field></div>
      {d.rows.length ? <><Table caption="Emails" rows={d.rows} columns={[
        { label: "To", main: true, cell: (r: any) => <>{r.to}<span className="sub"><Link href={emailPage(r)}>{emailName(r)}</Link></span></> },
        { label: "Result", cell: (r: any) => <EmailResult send={r} onChange={from.reload} /> }]} /><Pager more={d.more} /></>
        : <Empty title={q.get("status") ? "Nothing here" : "No emails yet"}><p className="muted">{q.get("status") ? "Choose another filter to see more." : "Every email you send will be listed with the real server reply."}</p></Empty>}
    </>}</Load>
  </>;
}
