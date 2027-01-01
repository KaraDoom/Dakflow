"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { type Spans, SpansField, WeekField } from "@/components/hours";
import { Button, ErrorNote, Field, Load, Note } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { date, zoneLabel } from "@/lib/format";

export default function WorkingHours() {
  const from = useApi("/calendar");
  return <Load from={from}>{(d) => <><Hours start={d} reload={from.reload} /><Special rows={d.blocked} reload={from.reload} /></>}</Load>;
}

function Hours({ start, reload }: { start: any; reload: () => Promise<void> }) {
  const [hours, setHours] = useState<Spans[]>(start.hours), { busy, error, run } = useAction(), [saved, setSaved] = useState(false);
  useEffect(() => setSaved(false), [hours]);
  return <form className="stack" noValidate onSubmit={(e) => { e.preventDefault(); run(async () => { await api("PUT", "/calendar", { hours }); await reload(); setSaved(true); }); }}>
    <h2>Every week</h2>
    <p className="muted">In {zoneLabel(start.timezone)}. <Link href="/app/settings">Change time zone</Link></p>
    <WeekField value={hours} onChange={setHours} />
    <ErrorNote error={error} />{saved && <Note kind="ok"><span>Working hours saved.</span></Note>}
    <div><Button main type="submit" busy={busy}>Save working hours</Button></div></form>;
}

function Special({ rows, reload }: { rows: any[]; reload: () => Promise<void> }) {
  const empty = { first: "", last: "", note: "" }, { busy, error, run } = useAction(), [f, setF] = useState(empty), [booked, setBooked] = useState(0), [hours, setHours] = useState<Spans>([]);
  const on = (k: keyof typeof f) => ({ value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  return <section className="section"><h2>Special days</h2>
    {rows.length > 0 ? <ul className="steps">{rows.map((b) => <li key={b.day}><span>{date(b.day)}<span className="sub">{[b.hours.length ? `Open ${b.hours.map((x: string[]) => x.join(" to ")).join(" and ")}` : "Closed", b.note].filter(Boolean).join(", ")}</span></span>
      <Button busy={busy} onClick={() => run(async () => { await api("DELETE", `/blocked-dates/${b.day}`); await reload(); })}>Use normal hours</Button></li>)}</ul> : <p className="muted">Add holidays, or days when you work at other times.</p>}
    {booked > 0 && <Note kind="warn"><span>{booked} {booked === 1 ? "appointment is" : "appointments are"} already booked on these days. Move or cancel them yourself.</span></Note>}
    <form className="form" noValidate onSubmit={(e) => { e.preventDefault(); run(async () => { const r = await api("POST", "/blocked-dates", { ...f, last: f.last || null, hours }); setBooked(r.already_booked); setF(empty); setHours([]); await reload(); }); }}>
      <div className="two"><Field label="First day"><input type="date" {...on("first")} /></Field><Field label="Last day" optional><input type="date" min={f.first} {...on("last")} /></Field></div>
      <fieldset className="field"><legend>On these days</legend><div className="row">
        <label className="check"><input type="radio" name="off" checked={!hours.length} onChange={() => setHours([])} /><span>Closed</span></label>
        <label className="check"><input type="radio" name="off" checked={hours.length > 0} onChange={() => setHours([["10:00", "14:00"]])} /><span>Other hours</span></label></div></fieldset>
      {hours.length > 0 && <div className="hours"><SpansField name="Special hours" value={hours} onChange={setHours} /></div>}
      <Field label="Reason" optional help="Only you see this."><input {...on("note")} autoComplete="off" /></Field>
      <ErrorNote error={error} /><div><Button type="submit" busy={busy} disabled={!f.first}>Save these days</Button></div></form></section>;
}
