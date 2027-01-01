"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { emailName, EmailResult } from "@/components/emails";
import { DateAndTime } from "@/components/moment";
import { Share } from "@/components/send";
import { Button, Confirm, ErrorNote, Head, Load, Note, Status } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { length, when } from "@/lib/format";

export default function Appointment() {
  const { id } = useParams<{ id: string }>(), from = useApi(`/appointments/${id}`, 10000), { busy, error, run } = useAction();
  const [moving, setMoving] = useState(false), [start, setStart] = useState("");
  const act = (what: string, body?: any) => run(async () => { await api("POST", `/appointments/${id}/${what}`, body); setMoving(false); await from.reload(); });
  return <Load from={from}>{(d) => {
    const open = d.status !== "cancelled" && !d.past;
    const canRepeat = open && !d.taken_down && !d.sends.some((x: any) => x.blocked || (x.kind !== "reminder" && ["queued", "sending", "unknown"].includes(x.status)));
    return <>
      <Head title={when(d.starts_at, d.timezone)} sub={`${d.service}, ${length(d.minutes)}`} back={["/app/appointments", "Back to appointments"]}><Status of={d.status} /></Head>
      <ErrorNote error={error} />
      {d.taken_down && <Note kind="error"><span>We took this appointment page down after a report. Contact us.</span></Note>}
      {d.email_problem && <Note kind="warn"><span>The client was not emailed about the last change: {d.email_problem} Tell them yourself.</span></Note>}
      {d.requested_start && open && <Note kind="warn"><span>The client asks to move to <strong>{when(d.requested_start, d.timezone)}</strong>.</span>
        <span className="row"><Button main busy={busy} onClick={() => act("request", { accept: true })}>Accept new time</Button><Button busy={busy} onClick={() => act("request", { accept: false })}>Keep old time</Button></span></Note>}
      <div className="split">
        <div className="stack">
          <h2>Client</h2>
          <dl className="facts">{[["Name", d.client_name], ["Email", d.client_email], ["Phone", d.client_phone], ["Booked by", ({ link: "Client, with your link", form: "You", csv: "You, from a file" } as Record<string, string>)[d.source]], ["Proposal", d.proposal && <Link href={`/app/proposals/${d.proposal.id}`}>{d.proposal.title}</Link>]].filter(([, v]) => v).map(([k, v]) => <div key={k as string}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
          {d.note && <><h2>Private note</h2><p className="wrap">{d.note}</p></>}
          {open && <><h2>Change</h2>
            {moving ? <div className="form"><DateAndTime service={d.service_id} zone={d.timezone} onChange={setStart} />
              <div className="row"><Button main busy={busy} disabled={!start} onClick={() => act("move", { start })}>Move and email the client</Button><Button onClick={() => setMoving(false)}>Go back</Button></div></div>
              : <div className="row"><Button onClick={() => setMoving(true)}>Move to a new time</Button>
                <Confirm danger busy={busy} label="Cancel appointment" question="The client gets an email." yes="Cancel appointment" onYes={() => act("cancel")} /></div>}
            <h2>Client’s page</h2><p className="muted">The client can confirm, cancel or ask for a new time here.</p><Share url={d.url} text={`Your appointment: ${d.service}`} /></>}
        </div>
        <section className="stack"><h2>Emails</h2>
          {d.sends.length ? <ul className="steps">{d.sends.map((x: any) => <li key={x.id}><div className="stack stack--tight"><strong>{emailName(x)}</strong><EmailResult send={x} onChange={from.reload} /></div></li>)}</ul> : <p className="muted">No emails for this appointment.</p>}
          {canRepeat && <div><Confirm busy={busy} label="Send confirmation again" question={`Email ${d.client_email}?`} yes="Send it" onYes={() => act("confirmation")} /></div>}</section>
      </div>
    </>;
  }}</Load>;
}
