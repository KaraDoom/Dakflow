"use client";
import { useParams } from "next/navigation";
import { Confirm, Empty, ErrorNote, Field, Head, Load, Pager, Status, Table, useQuery } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { fileUrl } from "@/lib/files";
import { count, dateTime } from "@/lib/format";

export default function Guests() {
  const { id } = useParams<{ id: string }>(), q = useQuery(), from = useApi(`/invitations/${id}/guests?${q.string}`, 15000), { busy, error, run } = useAction();
  return <Load from={from}>{(d) => <>
    <Head title="Guest list" sub={d.title} back={[`/app/invitations/${id}`, "Back to invitation"]}><a className="btn" href={fileUrl(`/invitations/${id}/guests.csv`)} download="guests.csv">Export CSV</a></Head>
    <ErrorNote error={error} />
    <dl className="facts facts--big">{[["People coming", d.totals.coming], ["Replied yes", d.totals.yes], ["Maybe", d.totals.maybe], ["No", d.totals.no]].map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{count(v)}</dd></div>)}</dl>
    <div className="filters"><Field label="Show"><select value={q.get("answer")} onChange={(e) => q.set({ answer: e.target.value })}>{[["", "All replies"], ["yes", "Yes"], ["maybe", "Maybe"], ["no", "No"]].map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></Field></div>
    {d.rows.length ? <><Table caption="Guests" rows={d.rows} columns={[
      { label: "Guest", main: true, cell: (r: any) => <>{r.name}<span className="sub">{r.contact}</span></> }, { label: "Reply", cell: (r: any) => <Status of={r.answer} /> },
      { label: "Guests", cell: (r: any) => <span className="fig">{count(r.guests)}</span> }, { label: "When", cell: (r: any) => dateTime(r.at) },
      { label: "", right: true, cell: (r: any) => <Confirm danger busy={busy} label="Remove" question="Remove this reply?" yes="Remove" onYes={() => run(async () => { await api("DELETE", `/invitations/${id}/guests/${r.id}`); await from.reload(); })} /> }]} /><Pager more={d.more} /></>
      : <Empty title={q.get("answer") ? "Nobody here" : "No replies yet"}><p className="muted">{q.get("answer") ? "Choose another filter." : "Replies show here as soon as guests answer."}</p></Empty>}
  </>}</Load>;
}
