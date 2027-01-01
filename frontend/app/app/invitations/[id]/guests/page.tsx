"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Button, Confirm, Empty, ErrorNote, Field, Head, Load, Note, Pager, Status, Table, useQuery } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { fileUrl } from "@/lib/files";
import { count, dateTime } from "@/lib/format";

export default function Guests() {
  const { id } = useParams<{ id: string }>(), q = useQuery(), from = useApi(`/invitations/${id}/guests?${q.string}`, 15000), { busy, error, run } = useAction(), [told, setTold] = useState("");
  return <Load from={from}>{(d) => <>
    <Head title="Guest list" sub={d.title} back={[`/app/invitations/${id}`, "Back to invitation"]}><a className="btn" href={fileUrl(`/invitations/${id}/guests.csv`)} download="guests.csv">Export CSV</a></Head>
    <ErrorNote error={error} />{told && <Note kind="ok"><span>{told}</span></Note>}
    <dl className="facts facts--big">{([["People coming", d.totals.coming], ...(d.capacity ? [["Places", d.capacity]] : []), ["Replied yes", d.totals.yes], ["Maybe", d.totals.maybe], ["No", d.totals.no], ...(d.totals.waiting ? [["Waiting list", d.totals.waiting]] : [])] as [string, number][]).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{count(v)}</dd></div>)}</dl>
    <div className="filters"><Field label="Show"><select value={q.get("answer")} onChange={(e) => q.set({ answer: e.target.value })}>{[["", "All replies"], ["yes", "Yes"], ["maybe", "Maybe"], ["no", "No"], ...(d.totals.waiting ? [["waiting", "Waiting list"]] : [])].map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></Field></div>
    {d.rows.length ? <><Table caption="Guests" rows={d.rows} columns={[
      { label: "Guest", main: true, cell: (r: any) => <>{r.name}<span className="sub">{r.contact}</span>{r.answers.map((a: any) => <span key={a.id} className="sub lines">{a.label}: {a.answer}</span>)}</> }, { label: "Reply", cell: (r: any) => r.waiting ? <Status of="maybe" word="Waiting list" /> : <Status of={r.answer} /> },
      { label: "Guests", cell: (r: any) => <span className="fig">{count(r.guests)}</span> }, { label: "When", cell: (r: any) => dateTime(r.at) },
      { label: "", right: true, cell: (r: any) => <span className="row">{r.waiting && <Button busy={busy} onClick={() => run(async () => { const x = await api("POST", `/invitations/${id}/guests/${r.id}/place`); setTold(x.emailed ? `${r.name} has a place now and gets an email.` : `${r.name} has a place now. Tell them yourself, because no email could be sent.`); await from.reload(); })}>Give a place</Button>}<Confirm danger busy={busy} label="Remove" question="Remove this reply?" yes="Remove" onYes={() => run(async () => { await api("DELETE", `/invitations/${id}/guests/${r.id}`); await from.reload(); })} /></span> }]} /><Pager more={d.more} /></>
      : <Empty title={q.get("answer") ? "Nobody here" : "No replies yet"}><p className="muted">{q.get("answer") ? "Choose another filter." : "Replies show here as soon as guests answer."}</p></Empty>}
  </>}</Load>;
}
