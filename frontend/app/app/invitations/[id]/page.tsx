"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { Addresses, people, queuedText } from "@/components/addresses";
import { InvitationCard } from "@/components/card";
import { EmailResult } from "@/components/emails";
import { AccountField, Share, useAccounts } from "@/components/send";
import { Button, Confirm, ErrorNote, Field, Head, Load, Note, Status } from "@/components/ui";
import { api, useAction, useApi, useKey } from "@/lib/api";
import { fileUrl } from "@/lib/files";
import { count } from "@/lib/format";

export default function Invitation() {
  const { id } = useParams<{ id: string }>(), router = useRouter(), from = useApi(`/invitations/${id}`, 10000), me = useApi("/settings"), { busy, error, run } = useAction();
  return <Load from={from}>{(d) => <>
    <Head title={d.title} back={["/app/invitations", "Back to invitations"]}>{!d.cancelled && <Link className="btn" href={`/app/invitations/${id}/edit`}>Edit</Link>}<Link className="btn btn--main" href={`/app/invitations/${id}/guests`}>Guest list</Link></Head>
    <ErrorNote error={error} />
    {d.taken_down && <Note kind="error"><span>We took this invitation down after a report. Contact us.</span></Note>}
    {d.cancelled && <Note><span>You cancelled this event. Its page says so.</span></Note>}
    {d.remind_problem && !d.past && <Note kind="warn"><span>A reminder was not sent: {d.remind_problem}</span></Note>}
    {d.changed && !d.past && !d.cancelled && <Tell id={id} d={d} what="news" reload={from.reload} />}
    <div className="pair">
      <div className="stack">
        <h2>Replies</h2>
        <dl className="facts">{[["People coming", d.capacity ? `${count(d.totals.coming)} of ${count(d.capacity)}` : count(d.totals.coming)], ["Maybe", count(d.totals.maybe)], ["No", count(d.totals.no)], ...(d.totals.waiting ? [["Waiting list", count(d.totals.waiting)]] : [])].map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
        <div className="row"><Status of={d.rsvp_open && !d.past && !d.cancelled ? "active" : "closed"} word={d.cancelled ? "The event is cancelled" : d.past ? "The event is over" : d.rsvp_open ? "Guests can reply" : "Replies are closed"} />
          {!d.past && !d.cancelled && <Button busy={busy} onClick={() => run(async () => { await api("POST", `/invitations/${id}/rsvp`, { open: !d.rsvp_open }); await from.reload(); })}>{d.rsvp_open ? "Close replies" : "Open replies again"}</Button>}</div>
        {!d.past && !d.cancelled && !d.taken_down && <Mail id={id} reload={from.reload} />}
        <Counts emails={d.emails} />
        {!d.taken_down && !d.cancelled && <><h2>Share the link</h2><Share url={d.url} text={d.title} /><p className="small muted">Anyone with this link can see the invitation and reply. Only you see the guest list.</p></>}
        {d.problems.length > 0 && <><h2>Emails with a problem</h2><ul className="steps">{d.problems.map((x: any) => <li key={x.id}><div className="stack stack--tight"><strong className="wrap">{x.to}</strong><EmailResult send={x} onChange={from.reload} /></div></li>)}</ul></>}
        {(d.reach > 0 || d.totals.coming + d.totals.maybe + d.totals.waiting > 0) && !d.past && !d.cancelled && <Tell id={id} d={d} what="cancel" reload={from.reload} />}
        {!Object.keys(d.emails).length && <div><Confirm danger busy={busy} label="Delete invitation" question="The link stops working and the replies are deleted." yes="Delete" onYes={() => run(async () => { await api("DELETE", `/invitations/${id}`); router.replace("/app/invitations"); })} /></div>}
      </div>
      <InvitationCard card={{ ...d, host: me.data?.name, image: d.has_image ? fileUrl(`/invitations/${id}/image`) : null }} />
    </div>
  </>}</Load>;
}

function Counts({ emails }: { emails: Record<string, number> }) {
  const waiting = (emails.queued ?? 0) + (emails.sending ?? 0), accepted = emails.accepted ?? 0;
  if (!waiting && !accepted) return null;
  return <p className="small muted">{count(accepted)} {accepted === 1 ? "email was" : "emails were"} accepted by your email server{waiting > 0 && `, ${count(waiting)} waiting`}. <Link href="/app/emails">See emails</Link></p>;
}

function Mail({ id, reload }: { id: string; reload: () => Promise<void> }) {
  const accounts = useAccounts(), { busy, error, run } = useAction(), [key, renew] = useKey(), [emails, setEmails] = useState(""), [done, setDone] = useState("");
  const n = people(emails);
  const send = () => run(async () => {
    const r = await api("POST", `/invitations/${id}/send`, { key, smtp_account_id: accounts.chosen, emails }); renew(); setEmails("");
    setDone(queuedText(r)); await reload();
  });
  return <section className="stack"><h2>Send by email</h2>
    <Addresses label="Guests’ email addresses" value={emails} onChange={(v) => { setEmails(v); setDone(""); }} error={error?.field === "emails" ? error.message : undefined} />
    <AccountField from={accounts} emails={n || 1} />{error?.field !== "emails" && <ErrorNote error={error} />}
      <div className="row"><Button main busy={busy} disabled={!accounts.chosen || !n} onClick={send}>{n > 1 ? `Send ${count(n)} invitations` : "Send invitation"}</Button><span className="small muted">{n ? `Uses ${count(n)} ${n === 1 ? "email" : "emails"}. ` : ""}The email has the date as a calendar file (.ics).</span></div>
    {done && <Note kind="ok"><span>{done}</span></Note>}</section>;
}

/** Email the guests about a change, or that the event is cancelled. */
function Tell({ id, d, what, reload }: { id: string; d: any; what: "news" | "cancel"; reload: () => Promise<void> }) {
  const accounts = useAccounts(d.remind_from ?? ""), { busy, error, run } = useAction(), [key, renew] = useKey(), [message, setMessage] = useState(""), [open, setOpen] = useState(what === "news"), stop = what === "cancel";
  const send = (email: boolean) => run(async () => { await api("POST", `/invitations/${id}/${what}`, { key, message, smtp_account_id: email ? accounts.chosen : null }); renew(); await reload(); });
  const people = `${count(d.reach)} ${d.reach === 1 ? "person" : "people"}`;
  if (!open) return <><h2>Cancel the event</h2><div><Button danger onClick={() => setOpen(true)}>Cancel event</Button></div></>;
  return <section className={stop ? "stack" : "alert"}><h2>{stop ? "Cancel the event" : "Tell your guests about the change?"}</h2>
    <p>{stop ? "The page will say that the event is cancelled. This cannot be undone." : "The page already shows the new details, but guests were not emailed."} {d.reach ? `This uses ${count(d.reach)} ${d.reach === 1 ? "email" : "emails"}, for guests you emailed and guests who replied with an email address.` : "No guest gave an email address, so tell them yourself."}</p>
    <div className="form">{d.reach > 0 && <><Field label="Message" optional><textarea rows={2} maxLength={2000} value={message} onChange={(e) => setMessage(e.target.value)} /></Field><AccountField from={accounts} emails={d.reach} /></>}<ErrorNote error={error} />
      <div className="row">{d.reach > 0 && <Button main={!stop} danger={stop} busy={busy} disabled={!accounts.chosen} onClick={() => send(true)}>{stop ? `Cancel and email ${people}` : `Email ${people}`}</Button>}
        <Button busy={busy} onClick={() => send(false)}>{stop ? "Cancel without an email" : "Do not email"}</Button>{stop && <Button onClick={() => setOpen(false)}>Go back</Button>}</div></div></section>;
}
