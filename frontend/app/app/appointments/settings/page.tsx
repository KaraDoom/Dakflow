"use client";
import Link from "next/link";
import { Copy } from "@/components/send";
import { WAYS } from "@/components/ways";
import { Confirm, Empty, ErrorNote, Load } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { length, money } from "@/lib/format";

export default function MeetingTypes() {
  const from = useApi("/calendar"), { busy, error, run } = useAction(), add = <Link className="btn btn--main" href="/app/appointments/types/new">Add meeting type</Link>;
  return <Load from={from}>{(d) => { const rows = d.services.filter((s: any) => s.active);
    return rows.length ? <section className="stack"><div className="row row--between"><p className="muted">What clients can book. Each one has its own link.</p>{add}</div><ErrorNote error={error} />
      <ul className="steps">{rows.map((s: any) => <li key={s.id}><span><Link href={`/app/appointments/types/${s.id}`}>{s.name}</Link>
        <span className="sub">{[length(s.minutes), s.ways.map((w: any) => WAYS[w.kind].name).join(" or "), s.price && money(s.price, d.currency), !s.listed && "Only with its link"].filter(Boolean).join(", ")}</span></span>
        <span className="row">{d.enabled && <Copy text={s.url} />}<Link className="btn" href={`/app/appointments/types/${s.id}`}>Edit</Link>
          <Confirm busy={busy} danger label="Remove" question="Booked appointments stay." yes="Remove" onYes={() => run(async () => { await api("PUT", `/services/${s.id}`, { name: s.name, minutes: s.minutes, active: false }); await from.reload(); })} /></span></li>)}</ul></section>
      : <Empty title="No meeting types yet"><p className="muted">Add what clients can book, such as a phone call, a video call or a visit.</p>{add}</Empty>; }}</Load>;
}
