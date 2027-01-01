"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { AccountField, Share, useAccounts } from "@/components/send";
import { Button, Confirm, Empty, ErrorNote, Field, Head, Load, Note } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { date, length, zoneLabel } from "@/lib/format";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export default function BookingSettings() {
  const from = useApi("/calendar");
  return <><Head title="Booking settings" sub="Your services, working hours and booking link." back={["/app/appointments", "Back to appointments"]} />
    <Load from={from}>{(d) => <>
      {d.taken_down && <Note kind="error"><span>We took your booking page down after a report. Contact us.</span></Note>}
      <Services rows={d.services} reload={from.reload} />
      <Hours start={d} reload={from.reload} />
      <Blocked rows={d.blocked} reload={from.reload} />
      <Online start={d} reload={from.reload} />
    </>}</Load></>;
}

function Services({ rows, reload }: { rows: any[]; reload: () => Promise<void> }) {
  const { busy, error, run } = useAction(), [name, setName] = useState(""), [minutes, setMinutes] = useState("30");
  const active = rows.filter((r) => r.active);
  return <section className="section"><h2>Services</h2>
    {active.length ? <ul className="steps">{active.map((s) => <li key={s.id}><span>{s.name}<span className="sub">{length(s.minutes)}</span></span>
      <Confirm busy={busy} danger label="Remove" question="Booked appointments stay." yes="Remove" onYes={() => run(async () => { await api("PUT", `/services/${s.id}`, { name: s.name, minutes: s.minutes, active: false }); await reload(); })} /></li>)}</ul>
      : <Empty title="No services yet"><p className="muted">Add what clients can book, such as “Haircut” or “First meeting”.</p></Empty>}
    <form className="form" noValidate onSubmit={(e) => { e.preventDefault(); run(async () => { await api("POST", "/services", { name, minutes: Number(minutes) }); setName(""); await reload(); }); }}>
      <div className="two"><Field label="Service name" error={error?.field === "name" ? error.message : undefined}><input value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" /></Field>
        <Field label="Length in minutes" error={error?.field === "minutes" ? "Use 5 to 720 minutes." : undefined}><input inputMode="numeric" value={minutes} onChange={(e) => setMinutes(e.target.value)} /></Field></div>
      {error && !error.field && <ErrorNote error={error} />}
      <div><Button type="submit" busy={busy} disabled={!name.trim() || !/^\d+$/.test(minutes)}>Add service</Button></div></form></section>;
}

function Hours({ start, reload }: { start: any; reload: () => Promise<void> }) {
  const [hours, setHours] = useState<[string, string][][]>(start.hours), { busy, error, run } = useAction(), [saved, setSaved] = useState(false);
  useEffect(() => setSaved(false), [hours]);
  const change = (day: number, value: [string, string][]) => setHours(hours.map((h, n) => n === day ? value : h));
  return <form className="section" noValidate onSubmit={(e) => { e.preventDefault(); run(async () => {
    await api("PUT", "/calendar", { hours }); await reload(); setSaved(true); }); }}>
    <h2>Working hours</h2>
    <p className="muted">In {zoneLabel(start.timezone)}. <Link href="/app/settings">Change time zone</Link></p>
    <ul className="hours">{DAYS.map((name, d) => <li key={name}>
      <label className="check"><input type="checkbox" checked={hours[d].length > 0} onChange={(e) => change(d, e.target.checked ? [["10:00", "18:00"]] : [])} /><span>{name}</span></label>
      {hours[d].length ? <div className="stack stack--tight">{hours[d].map(([a, b], n) => <div className="row" key={n}>
        <input className="input" type="time" aria-label={`${name}, opens`} value={a} onChange={(e) => change(d, hours[d].map((x, i) => i === n ? [e.target.value, b] : x))} /><span>to</span>
        <input className="input" type="time" aria-label={`${name}, closes`} value={b} onChange={(e) => change(d, hours[d].map((x, i) => i === n ? [a, e.target.value] : x))} />
        {n > 0 ? <Button onClick={() => change(d, hours[d].filter((_, i) => i !== n))}>Remove</Button> : hours[d].length < 3 && <Button onClick={() => change(d, [...hours[d], ["19:00", "21:00"]])}>Add more hours</Button>}</div>)}</div>
        : <span className="muted check">Closed</span>}</li>)}</ul>
    <ErrorNote error={error} />{saved && <Note kind="ok"><span>Working hours saved.</span></Note>}
    <div><Button main type="submit" busy={busy}>Save working hours</Button></div></form>;
}

function Online({ start, reload }: { start: any; reload: () => Promise<void> }) {
  const [enabled, setEnabled] = useState(start.enabled), accounts = useAccounts(start.smtp_account_id ?? ""), { busy, error, run } = useAction(), [saved, setSaved] = useState(false);
  useEffect(() => setSaved(false), [enabled, accounts.chosen]);
  return <><form className="section" noValidate onSubmit={(e) => { e.preventDefault(); run(async () => {
    await api("PUT", "/calendar", { enabled, smtp_account_id: accounts.chosen || null }); await reload(); setSaved(true); }); }}>
    <div className="form">
      <h2>Online booking</h2>
      {!start.captcha_ready && <Note kind="warn"><span>Clients cannot book by themselves yet, because we have not switched this on. Contact us. You can already add appointments yourself.</span></Note>}
      <label className="check"><input type="checkbox" checked={enabled} disabled={!start.captcha_ready && !start.enabled} onChange={(e) => setEnabled(e.target.checked)} /><span>Let clients book with my link<span className="help" style={{ display: "block" }}>They see only your free times, from 2 hours to 60 days ahead.</span></span></label>
      <AccountField from={accounts} />
      <ErrorNote error={error} />{saved && <Note kind="ok"><span>Saved.</span></Note>}
      <div><Button type="submit" busy={busy} disabled={!start.captcha_ready && !start.enabled}>Save online booking</Button></div></div></form>
    {start.enabled && !start.taken_down && <section className="section"><h2>Your booking link</h2><p><a href={start.url} target="_blank" rel="noreferrer" className="wrap">{start.url}</a></p><Share url={start.url} text="Book an appointment" /></section>}</>;
}

function Blocked({ rows, reload }: { rows: any[]; reload: () => Promise<void> }) {
  const { busy, error, run } = useAction(), [f, setF] = useState({ first: "", last: "", note: "" }), [booked, setBooked] = useState(0);
  const on = (k: keyof typeof f) => ({ value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  return <section className="section"><h2>Blocked dates</h2>
    {rows.length > 0 ? <ul className="steps">{rows.map((b) => <li key={b.day}><span>{date(b.day)}{b.note && <span className="sub">{b.note}</span>}</span>
      <Button busy={busy} onClick={() => run(async () => { await api("DELETE", `/blocked-dates/${b.day}`); await reload(); })}>Open again</Button></li>)}</ul> : <p className="muted">Nothing is blocked. Add holidays and days off here.</p>}
    {booked > 0 && <Note kind="warn"><span>{booked} {booked === 1 ? "appointment is" : "appointments are"} already booked on these days. Move or cancel them yourself.</span></Note>}
    <form className="form" noValidate onSubmit={(e) => { e.preventDefault(); run(async () => { const r = await api("POST", "/blocked-dates", { ...f, last: f.last || null }); setBooked(r.already_booked); setF({ first: "", last: "", note: "" }); await reload(); }); }}>
      <div className="two"><Field label="First day"><input type="date" {...on("first")} /></Field><Field label="Last day" optional><input type="date" min={f.first} {...on("last")} /></Field></div>
      <Field label="Reason" optional help="Only you see this."><input {...on("note")} autoComplete="off" /></Field>
      <ErrorNote error={error} /><div><Button type="submit" busy={busy} disabled={!f.first}>Block these days</Button></div></form></section>;
}
