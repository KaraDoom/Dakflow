"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { guestList, GuestsField, useMessage } from "@/components/appointments";
import { emailName, EmailResult } from "@/components/emails";
import { DateAndTime } from "@/components/moment";
import { Given } from "@/components/questions";
import { Share } from "@/components/send";
import { MAKERS, WAYS } from "@/components/ways";
import { Button, Confirm, ErrorNote, Field, Head, Load, Note, Status } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { length, money, when } from "@/lib/format";

export default function Appointment() {
  const { id } = useParams<{ id: string }>(), from = useApi(`/appointments/${id}`, 10000), { busy, error, run } = useAction(), message = useMessage();
  const [doing, start] = useState(""), [at, setAt] = useState("");
  const act = (what: string, body?: any) => run(async () => { await api("POST", `/appointments/${id}/${what}`, body); start(""); message.clear(); await from.reload(); });
  return <Load from={from}>{(d) => {
    const pending = d.status === "pending", open = d.status !== "cancelled" && !d.past, back = <Button onClick={() => start("")}>Go back</Button>;
    const canRepeat = open && !pending && !d.taken_down && !d.sends.some((x: any) => x.blocked || (x.kind !== "reminder" && ["queued", "sending", "unknown"].includes(x.status)));
    return <>
      <Head title={when(d.starts_at, d.timezone)} sub={`${d.service}, ${length(d.minutes)}`} back={["/app/appointments", "Back to appointments"]}><Status of={d.status} /></Head>
      <ErrorNote error={error} />
      {d.taken_down && <Note kind="error"><span>We took this appointment page down after a report. Contact us.</span></Note>}
      {d.email_problem && <Note kind="warn"><span>The client was not emailed about the last change: {d.email_problem} Tell them yourself.</span></Note>}
      {d.sync_problem && open && <Note kind="warn"><span>{d.sync_problem} The appointment itself is fine. See <Link href="/app/appointments/settings/connections">Calendar and video</Link>.</span></Note>}
      {pending && open && <Note kind="warn"><span>The client asks for this time. It is kept until you answer.</span>
        <span className="row"><Button main busy={busy} onClick={() => act("accept")}>Accept</Button><Button busy={busy} onClick={() => start("decline")}>Say no</Button></span></Note>}
      {doing === "decline" && <div className="form">{message.field}<div className="row"><Button danger busy={busy} onClick={() => act("cancel", { message: message.text })}>Say no and email the client</Button>{back}</div></div>}
      {d.requested_start && open && <Note kind="warn"><span>The client asks to move to <strong>{when(d.requested_start, d.timezone)}</strong>.</span>
        <span className="row"><Button main busy={busy} onClick={() => act("request", { accept: true })}>Accept new time</Button><Button busy={busy} onClick={() => act("request", { accept: false })}>Keep old time</Button></span></Note>}
      <div className="split">
        <div className="stack">
          <h2>Client</h2>
          <dl className="facts">{[["Name", d.client_name], ["Email", d.client_email], ["Phone", d.client_phone], ["More people", d.guests.length > 0 && d.guests.map((g: any) => g.email).join(", ")], ["Booked by", ({ link: "Client, with your link", form: "You", csv: "You, from a file" } as Record<string, string>)[d.source]], ["Proposal", d.proposal && <Link href={`/app/proposals/${d.proposal.id}`}>{d.proposal.title}</Link>], ["Price", d.price && money(d.price, d.currency)], ["Client’s time zone", d.client_zone && d.client_zone !== d.timezone && when(d.starts_at, d.client_zone)]].filter(([, v]) => v).map(([k, v]) => <div key={k as string}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
          <h2>How you meet</h2><p><strong>{WAYS[d.way.kind].name}</strong><br /><span className="wrap lines">{d.way.link ? <a href={d.way.link} target="_blank" rel="noreferrer">{d.way.link}</a> : d.way.address || d.way.phone || (d.way.kind === "phone" ? d.way.caller === "client" ? "The client calls you." : <>You call <a href={`tel:${d.client_phone.replace(/[^+\d]/g, "")}`}>{d.client_phone}</a>.</> : d.way.kind === "video" ? d.way.make && !d.sync_problem ? `The ${MAKERS[d.way.make]} link is being made.` : "There is no link yet. Add one, and the client gets it by email." : "At your address in Settings.")}</span></p>
          {d.answers.length > 0 && <><h2>Answers</h2><Given answers={d.answers} /></>}
          {d.note && <><h2>Private note</h2><p className="wrap lines">{d.note}</p></>}
          {open && !pending && <><h2>Change</h2>
            {doing === "move" ? <div className="form"><DateAndTime service={d.service_id} zone={d.timezone} onChange={setAt} />{message.field}<div className="row"><Button main busy={busy} disabled={!at} onClick={() => act("move", { start: at, message: message.text })}>Move and email the client</Button>{back}</div></div>
              : doing === "way" ? <WayForm d={d} message={message.field} busy={busy} back={back} onSave={(way) => act("way", { ...way, message: message.text })} />
              : doing === "people" ? <People d={d} busy={busy} back={back} onSave={(guests) => act("guests", { guests })} />
              : doing === "cancel" ? <div className="form">{message.field}<div className="row"><Button danger busy={busy} onClick={() => act("cancel", { message: message.text })}>Cancel and email the client</Button>{back}</div></div>
              : doing !== "decline" && <div className="row"><Button onClick={() => start("move")}>Move to a new time</Button><Button onClick={() => start("way")}>{d.way.kind === "video" && !d.way.link ? "Add the video link" : "Change how you meet"}</Button><Button onClick={() => start("people")}>{d.guests.length ? "Change people" : "Add people"}</Button><Button danger onClick={() => start("cancel")}>Cancel appointment</Button></div>}
            <h2>Client’s page</h2><p className="muted">The client can confirm, cancel or change the time here.</p><Share url={d.url} text={`Your appointment: ${d.service}`} /></>}
        </div>
        <section className="stack"><h2>Emails</h2>
          {d.sends.length ? <ul className="steps">{d.sends.map((x: any) => <li key={x.id}><div className="stack stack--tight"><strong>{emailName(x)}</strong>{x.to !== d.client_email && <span className="small muted wrap">{x.to}</span>}<EmailResult send={x} onChange={from.reload} /></div></li>)}</ul> : <p className="muted">No emails for this appointment.</p>}
          {canRepeat && <div><Confirm busy={busy} label="Send confirmation again" question={`Email ${d.client_email}?`} yes="Send it" onYes={() => act("confirmation")} /></div>}</section>
      </div>
    </>;
  }}</Load>;
}

function WayForm({ d, message, busy, back, onSave }: { d: any; message: React.ReactNode; busy: boolean; back: React.ReactNode; onSave: (way: any) => void }) {
  const [w, setW] = useState<any>({ caller: "us", phone: "", link: "", address: "", ...d.way }), on = (k: string) => ({ value: w[k], onChange: (e: any) => setW({ ...w, [k]: e.target.value }) });
  return <div className="form">
    <Field label="How you meet"><select {...on("kind")}>{Object.entries(WAYS).map(([k, x]) => <option key={k} value={k}>{x.name}</option>)}</select></Field>
    {w.kind === "phone" && <Field label="Who calls?"><select {...on("caller")}><option value="us">We call the client</option><option value="client">The client calls us</option></select></Field>}
    {w.kind === "phone" && w.caller === "client" && <Field label="Number to call" optional help="Without one: your phone from Settings."><input type="tel" {...on("phone")} maxLength={30} /></Field>}
    {w.kind === "video" && <Field label="Link to the video call"><input type="url" inputMode="url" placeholder="https://" {...on("link")} /></Field>}
    {(w.kind === "in_person" || w.kind === "client_place") && <Field label="Address" optional={w.kind === "in_person"} help={w.kind === "in_person" ? "Without one: your address from Settings." : undefined}><textarea rows={2} maxLength={300} {...on("address")} /></Field>}
    {message}<div className="row"><Button main busy={busy} onClick={() => onSave({ kind: w.kind, caller: w.caller, phone: w.phone, link: w.link, address: w.address })}>Save and email the client</Button>{back}</div></div>;
}

function People({ d, busy, back, onSave }: { d: any; busy: boolean; back: React.ReactNode; onSave: (guests: any[]) => void }) {
  const [text, setText] = useState(d.guests.map((g: any) => g.email).join("\n")), names = Object.fromEntries(d.guests.map((g: any) => [g.email, g.name]));
  return <div className="form"><GuestsField value={text} onChange={setText} /><p className="small muted">New people get the confirmation. People you take out get a cancellation.</p>
    <div className="row"><Button main busy={busy} onClick={() => onSave(guestList(text).map((g) => ({ ...g, name: names[g.email] ?? "" })))}>Save people</Button>{back}</div></div>;
}
