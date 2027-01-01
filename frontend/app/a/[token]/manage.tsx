"use client";
import { useState } from "react";
import { MonthPicker } from "@/components/month";
import { isRemote, wayName } from "@/components/ways";
import { Button, Confirm, ErrorNote, Note } from "@/components/ui";
import { api, useAction } from "@/lib/api";
import { fileUrl } from "@/lib/files";
import { longDay, money, time, whenNamed, zoneLabel } from "@/lib/format";

/** How the client gets to the meeting. */
function Place({ d }: { d: any }) {
  const { way: w, business: b } = d;
  if (w.kind === "video") return <div className="stack stack--tight"><p>Video call</p>{w.link ? d.status !== "cancelled" && !d.ended && <p><a className="btn btn--main" href={w.link} target="_blank" rel="noreferrer nofollow">Join the video call</a></p> : <p>{b.name} will send you the link.</p>}</div>;
  if (w.kind === "phone") { const phone = w.phone || b.phone; return w.caller === "client" ? <p>Phone call. Call {b.name} at <a href={`tel:${phone.replace(/[^+\d]/g, "")}`}>{phone}</a>.</p> : <p>Phone call. {b.name} calls you.</p>; }
  const address = w.address || b.address;
  return <div className="stack stack--tight"><p className="card__place">{w.kind === "client_place" ? `${wayName(w.kind)}\n` : ""}{address}</p>
    {w.kind === "in_person" && address && <p><a href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(address)}`} target="_blank" rel="noreferrer">Open in Google Maps</a></p>}</div>;
}

export function Manage({ token, start }: { token: string; start: any }) {
  const [d, setD] = useState(start), [asking, ask] = useState(false), [slot, setSlot] = useState(""), { busy, error, run } = useAction();
  const path = `/public/appointments/${token}`, zone = isRemote(d.way) && d.zone ? d.zone : d.timezone;
  const act = (action: string, at?: string) => run(async () => { await api("POST", path, { action, start: at ?? null }); setD(await api("GET", path)); ask(false); });
  const open = d.status !== "cancelled" && !d.past, name = d.business.name, pending = d.status === "pending";
  return <div className="stack">
    <article className="card" aria-label="Appointment"><div className="card__in">
      <p className="muted">{name}</p>
      <h1 className="card__title">{d.service}</h1>
      <p className="card__when">{longDay(d.starts_at, zone)}<br />{time(d.starts_at, zone)} to {time(d.ends_at, zone)} ({zoneLabel(zone, d.starts_at)})
        {zone !== d.timezone && <><br /><span className="muted small">{whenNamed(d.starts_at, d.timezone)} for {name}</span></>}</p>
      <Place d={d} />
      {d.price && <p>Price: {money(d.price, d.currency)}</p>}
      <p className="sheet__addr">{[d.business.phone, d.business.email].filter(Boolean).join("\n")}</p>
    </div></article>
    <ErrorNote error={error} />
    {d.status === "cancelled" ? <Note><span>This appointment is cancelled. Contact {name} to book again.{d.message && <span className="sub lines">{name} wrote: {d.message}</span>}</span></Note>
      : d.past ? <Note><span>This appointment has already started or is over.</span></Note>
      : pending ? <Note kind="warn"><span>{name} must say yes first. The time is kept for you, and the answer comes by email.</span></Note>
      : d.requested_start ? <Note kind="warn"><span>You asked to move to {whenNamed(d.requested_start, zone)}. {name} will answer by email. Until then, your time above stays booked.</span></Note>
      : d.status === "confirmed" && <Note kind="ok"><span>Thank you. {name} knows that you are coming.</span></Note>}
    {open && !asking && <div className="row">
      {d.status === "booked" && <Button main busy={busy} onClick={() => act("confirm")}>Confirm I am coming</Button>}
      {!pending && <a className="btn" href={fileUrl(`${path}/event.ics`)}>Add to calendar</a>}
      {d.can_change && <>{!pending && <Button onClick={() => ask(true)}>{d.moves ? "Move to a new time" : "Ask for a new time"}</Button>}
      <Confirm danger busy={busy} label={pending ? "Take back my request" : "Cancel appointment"} question={pending ? "Take it back?" : "Cancel this appointment?"} yes={pending ? "Yes, take it back" : "Yes, cancel"} onYes={() => act("cancel")} /></>}</div>}
    {open && !d.can_change && <p className="muted">It is too late to change this here. Contact {name}{d.business.phone && ` at ${d.business.phone}`}.</p>}
    {open && asking && <section className="stack"><h2>{d.moves ? "Choose a new time" : "Ask for a new time"}</h2>
      <MonthPicker path={`${path}/times`} zone={zone} ahead={d.days_ahead} value={slot} onChange={setSlot} />
      <div className="row"><Button main busy={busy} disabled={!slot} onClick={() => act("new_time", slot)}>{d.moves ? "Move to this time" : "Ask for this time"}</Button><Button onClick={() => ask(false)}>Go back</Button></div></section>}
    {d.pay && <section className={d.pay.upi ? "pay" : "stack"} aria-label="Payment">{d.pay.upi && <img src={d.pay.qr} width="148" height="148" alt={`UPI QR code to pay ${name}`} />}
      <div className="stack stack--tight"><h2>Pay {money(d.price, d.currency)}</h2>{d.pay.upi && <><p>Scan the code with any UPI app.</p><p><a className="btn" href={d.pay.upi}>Pay with a UPI app</a></p></>}
        {d.pay.link && <p><a className="btn" href={d.pay.link} rel="noreferrer nofollow" target="_blank">Pay online</a></p>}<p className="small muted">You pay {name} directly. Check the name before you pay.</p></div></section>}
  </div>;
}
