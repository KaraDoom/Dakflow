"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Addresses, people, queuedText } from "@/components/addresses";
import { guestList, GuestsField, usesText } from "@/components/appointments";
import { AccountField, type Accounts, Copy, useAccounts } from "@/components/send";
import { DateAndTime } from "@/components/moment";
import { MAKERS, WAYS } from "@/components/ways";
import { Button, Empty, ErrorNote, Field, Head, Load, Note } from "@/components/ui";
import { api, useAction, useApi, useKey } from "@/lib/api";
import { count, length } from "@/lib/format";

export default function NewAppointment() {
  const from = useApi("/calendar"), [by, setBy] = useState("me");
  return <><Head title="Add appointment" back={["/app/appointments", "Back to appointments"]} />
    <Load from={from}>{(d) => { const types = d.services.filter((s: any) => s.active);
      return types.length ? <>
        <fieldset className="field"><legend>Who chooses the time?</legend><div className="slots slots--wide" style={{ maxWidth: 520 }}>{[["me", "I choose it"], ["client", "The client chooses it"]].map(([v, t]) => <label key={v} className="slot"><input type="radio" name="by" checked={by === v} onChange={() => setBy(v)} /><span>{t}</span></label>)}</div></fieldset>
        {by === "me" ? <Form calendar={d} types={types} /> : <Invite calendar={d} types={types} />}</> : <Empty title="Add a meeting type first"><p className="muted">A meeting type has a name, a length and a way to meet, such as “First call, 30 minutes, by phone”.</p><Link className="btn" href="/app/appointments/types/new">Add meeting type</Link></Empty>; }}</Load></>;
}

const typeField = (types: any[], value: string, onChange: (id: string) => void) => <Field label="Meeting type"><select name="service_id" value={value} onChange={(e) => onChange(e.target.value)}>{types.map((s) => <option key={s.id} value={s.id}>{s.name}, {length(s.minutes)}</option>)}</select></Field>;

function Form({ calendar, types }: { calendar: any; types: any[] }) {
  const router = useRouter(), accounts = useAccounts(calendar.smtp_account_id ?? ""), { busy, error, run, clear } = useAction(), [key] = useKey();
  const [f, setF] = useState({ service_id: types[0].id, way: types[0].ways[0].kind, client_name: "", client_email: "", client_phone: "", address: "", link: "", note: "" }), [start, setStart] = useState(""), [guests, setGuests] = useState("");
  const on = (k: keyof typeof f) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) }), wrong = (k: string) => error?.field === k ? error.message : undefined;
  const type = types.find((t) => t.id === f.service_id), way = type.ways.find((w: any) => w.kind === f.way), calls = f.way === "phone" && way.caller !== "client", n = 1 + guestList(guests).length;
  return <form className="form" noValidate onChange={() => error && clear()} onSubmit={(e) => { e.preventDefault(); run(async () => {
    const r = await api("POST", "/appointments", { ...f, start, guests: guestList(guests), smtp_account_id: accounts.chosen, key }); router.push(`/app/appointments/${r.id}`); }); }}>
    {typeField(types, f.service_id, (id) => setF({ ...f, service_id: id, way: types.find((t) => t.id === id).ways[0].kind }))}
    {type.ways.length > 1 && <Field label="How you meet"><select {...on("way")}>{type.ways.map((w: any) => <option key={w.kind} value={w.kind}>{WAYS[w.kind].name}</option>)}</select></Field>}
    {f.way === "video" && <Field label="Link to the video call" optional={!!(way.link || way.make)} error={wrong("link")} help={way.make ? `Without one: a new ${MAKERS[way.make]} link.` : way.link ? "Without one: the link of this meeting type." : "You can also add it later."}><input {...on("link")} type="url" inputMode="url" placeholder="https://" /></Field>}
    {f.way === "client_place" && <Field label="Client’s address" error={wrong("address")}><textarea {...on("address")} rows={2} maxLength={300} /></Field>}
    <DateAndTime service={f.service_id} zone={calendar.timezone} onChange={setStart} />
    <h2>Client</h2>
    <Field label="Name" error={wrong("client_name")}><input {...on("client_name")} autoComplete="off" /></Field>
    <div className="two"><Field label="Email" error={wrong("client_email")}><input {...on("client_email")} type="email" autoComplete="off" /></Field>
      <Field label="Phone" optional={!calls} error={wrong("client_phone")}><input {...on("client_phone")} type="tel" autoComplete="off" /></Field></div>
    <details className="more"><summary>More people and a private note</summary><div className="form"><GuestsField value={guests} onChange={setGuests} error={error?.field?.startsWith("guests") ? error.message : undefined} />
      <Field label="Private note" optional help="Only you see this."><textarea {...on("note")} rows={2} /></Field></div></details>
    <AccountField from={accounts} emails={n} />
    <p className="small muted">{usesText(type.reminders, n)} The confirmation has a calendar invite. Reminders that would be too late are left out.</p>
    <ErrorNote error={error} />
    <div><Button main type="submit" busy={busy} disabled={!start || !accounts.chosen}>Book and email the client</Button></div>
  </form>;
}

/** The client gets an email with a link to the free times. */
function Invite({ calendar, types }: { calendar: any; types: any[] }) {
  const accounts: Accounts = useAccounts(calendar.smtp_account_id ?? ""), { busy, error, run, clear } = useAction(), [key, renew] = useKey();
  const [id, setId] = useState(types[0].id), [emails, setEmails] = useState(""), [message, setMessage] = useState(""), [done, setDone] = useState(""), n = people(emails), type = types.find((t) => t.id === id);
  if (!calendar.enabled) return <Note kind="warn"><span>Open online booking first, so that clients can choose a time.</span><Link className="btn" href="/app/appointments/settings/online">Booking page</Link></Note>;
  return <form className="form" noValidate onChange={() => error && clear()} onSubmit={(e) => { e.preventDefault(); run(async () => {
    const r = await api("POST", `/services/${id}/invite`, { key, emails, message, smtp_account_id: accounts.chosen }); renew(); setEmails(""); setDone(queuedText(r)); }); }}>
    {typeField(types, id, setId)}
    <Addresses label="Clients’ email addresses" value={emails} onChange={(v) => { setEmails(v); setDone(""); }} error={error?.field === "emails" ? error.message : undefined} />
    <Field label="Message" optional><textarea value={message} rows={3} maxLength={2000} onChange={(e) => setMessage(e.target.value)} /></Field>
    <AccountField from={accounts} emails={n || 1} />
    {error?.field !== "emails" && <ErrorNote error={error} />}{done && <Note kind="ok"><span>{done}</span></Note>}
    <div className="row"><Button main type="submit" busy={busy} disabled={!accounts.chosen || !n}>{n > 1 ? `Invite ${count(n)} people` : "Send the invitation"}</Button><Copy text={type.url} label="Copy the link instead" /></div>
    <p className="small muted">{n > 0 && `Uses ${count(n)} ${n === 1 ? "email" : "emails"}. `}Each person gets a button that opens your free times for this meeting.</p>
  </form>;
}
