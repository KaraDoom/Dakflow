"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Button, Confirm, ErrorNote, Head, Load, Note, Status, Table } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { count, dateTime } from "@/lib/format";

export default function ToEveryone() {
  const { id } = useParams<{ id: string }>(), from = useApi(`/admin/announcements/${id}`, 5000), { busy, error, run } = useAction();
  const next = (what: string) => run(async () => { await api("POST", `/admin/announcements/${id}/next`, { do: what }); await from.reload(); });
  return <Load from={from}>{(d) => { const c = d.counts; return <>
    <Head title={d.subject} sub={`${d.news ? "News or an offer" : "A notice"} to all customers, ${dateTime(d.at)}`} back={["/admin/email", "Back to write email"]} />
    <ErrorNote error={error} />
    {d.paused && <Note kind="error"><span className="wrap"><strong>Your mail server stopped taking emails, so the rest waits.</strong> {d.paused}</span><Link className="btn" href="/admin/set-up">Open set-up</Link><Button main busy={busy} onClick={() => next("continue")}>Continue</Button></Note>}
    <dl className="facts">{[["Accepted by server", c.accepted], ["Waiting", c.waiting], ["Refused", c.failed], ["Unclear", c.unknown], ["Left out", c.left_out]].map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{count(v)}</dd></div>)}</dl>
    {c.waiting > 0 && <div className="row"><Confirm danger busy={busy} label="Stop the rest" question="The ones that wait will not be sent." yes="Stop them" onYes={() => next("stop")} />{!d.paused && <span className="small muted">About 6 go out each minute. You can close this page.</span>}</div>}
    {c.failed > 0 && <div><Button busy={busy} onClick={() => next("retry")}>Try the refused ones again</Button></div>}
    {c.unknown > 0 && <p className="small muted">Unclear means that the connection broke before the server answered. These are not sent again, so that nobody gets it twice.</p>}
    <section className="section"><h2>Message</h2><p style={{ whiteSpace: "pre-wrap" }} className="wrap">{d.message}</p></section>
    <section className="section"><h2>Each customer</h2><Table caption="Customers" rows={d.sends} columns={[
      { label: "Customer", main: true, cell: (r: any) => <><Link href={`/admin/customers/${r.business_id}`}>{r.business}</Link><span className="sub">{r.to}</span></> },
      { label: "Result", cell: (r: any) => <><Status of={r.status === "skipped" ? "cancelled" : r.status} word={r.status === "skipped" ? "Left out" : r.status === "failed" ? "Refused" : undefined} />{r.detail && <span className="sub wrap">{r.detail}</span>}</> }]} /></section>
  </>; }}</Load>;
}
