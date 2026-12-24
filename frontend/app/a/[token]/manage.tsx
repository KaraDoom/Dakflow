"use client";
import { useState } from "react";
import { TimePicker } from "@/components/times";
import { Button, Confirm, ErrorNote, Note } from "@/components/ui";
import { api, useAction } from "@/lib/api";
import { HOME, longDay, time, when } from "@/lib/format";

export function Manage({ token, start }: { token: string; start: any }) {
  const [d, setD] = useState(start), [asking, ask] = useState(false), [slot, setSlot] = useState(""), { busy, error, run } = useAction();
  const path = `/public/appointments/${token}`;
  const act = (action: string, at?: string) => run(async () => { await api("POST", path, { action, start: at ?? null }); setD(await api("GET", path)); ask(false); });
  const open = d.status !== "cancelled" && !d.past, name = d.business.name;
  return <div className="stack">
    <article className="card" aria-label="Appointment"><div className="card__in">
      <p className="muted">{name}</p>
      <h1 className="card__title">{d.service}</h1>
      <p className="card__when">{longDay(d.starts_at, d.timezone)}<br />{time(d.starts_at, d.timezone)} to {time(d.ends_at, d.timezone)}, {d.timezone === HOME ? "India time" : `${d.timezone.replaceAll("_", " ")} time`}</p>
      <p className="card__place">{[d.business.address, d.business.phone, d.business.email].filter(Boolean).join("\n")}</p>
    </div></article>
    <ErrorNote error={error} />
    {d.status === "cancelled" ? <Note><span>This appointment is cancelled. Contact {name} to book again.</span></Note>
      : d.past ? <Note><span>This appointment has already started or is over.</span></Note>
      : d.requested_start ? <Note kind="warn"><span>You asked to move to {when(d.requested_start, d.timezone)}. {name} will answer by email. Until then, your time above stays booked.</span></Note>
      : d.status === "confirmed" && <Note kind="ok"><span>Thank you. {name} knows that you are coming.</span></Note>}
    {open && !asking && <div className="row">
      {d.status === "booked" && <Button main busy={busy} onClick={() => act("confirm")}>Confirm I am coming</Button>}
      <Button onClick={() => ask(true)}>Ask for a new time</Button>
      <Confirm danger busy={busy} label="Cancel appointment" question="Cancel this appointment?" yes="Yes, cancel" onYes={() => act("cancel")} /></div>}
    {open && asking && <section className="stack"><h2>Ask for a new time</h2>
      <TimePicker path={`${path}/times`} zone={d.timezone} value={slot} onChange={setSlot} />
      <div className="row"><Button main busy={busy} disabled={!slot} onClick={() => act("new_time", slot)}>Ask for this time</Button><Button onClick={() => ask(false)}>Go back</Button></div></section>}
  </div>;
}
