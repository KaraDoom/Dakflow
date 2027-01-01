"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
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
    <Head title={d.title} back={["/app/invitations", "Back to invitations"]}><Link className="btn" href={`/app/invitations/${id}/edit`}>Edit</Link><Link className="btn btn--main" href={`/app/invitations/${id}/guests`}>Guest list</Link></Head>
    <ErrorNote error={error} />
    {d.taken_down && <Note kind="error"><span>We took this invitation down after a report. Contact us.</span></Note>}
    <div className="pair">
      <div className="stack">
        <h2>Replies</h2>
        <dl className="facts">{[["People coming", d.totals.coming], ["Maybe", d.totals.maybe], ["No", d.totals.no]].map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{count(v)}</dd></div>)}</dl>
        <div className="row"><Status of={d.rsvp_open && !d.past ? "active" : "closed"} word={d.past ? "The event is over" : d.rsvp_open ? "Guests can reply" : "Replies are closed"} />
          {!d.past && <Button busy={busy} onClick={() => run(async () => { await api("POST", `/invitations/${id}/rsvp`, { open: !d.rsvp_open }); await from.reload(); })}>{d.rsvp_open ? "Close replies" : "Open replies again"}</Button>}</div>
        {!d.past && !d.taken_down && <Mail id={id} reload={from.reload} />}
        <Counts emails={d.emails} />
        {!d.taken_down && <><h2>Share the link</h2><Share url={d.url} text={d.title} /><p className="small muted">Anyone with this link can see the invitation and reply. Only you see the guest list.</p></>}
        {d.problems.length > 0 && <><h2>Emails with a problem</h2><ul className="steps">{d.problems.map((x: any) => <li key={x.id}><div className="stack stack--tight"><strong className="wrap">{x.to}</strong><EmailResult send={x} onChange={from.reload} /></div></li>)}</ul></>}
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
  const n = new Set(emails.toLowerCase().split(/[\s,;]+/).filter(Boolean)).size;
  const send = () => run(async () => {
    const r = await api("POST", `/invitations/${id}/send`, { key, smtp_account_id: accounts.chosen, emails }); renew(); setEmails("");
    const skipped = [r.already && `${count(r.already)} already had it`, r.blocked && `${count(r.blocked)} opted out or bounced before`].filter(Boolean).join(", ");
    setDone(`${count(r.queued)} ${r.queued === 1 ? "email is" : "emails are"} queued.${skipped ? ` Left out: ${skipped}.` : ""}`); await reload();
  });
  return <section className="stack"><h2>Send by email</h2>
    <Field label="Guests’ email addresses" help="One on each line, or with commas. Each person gets this invitation only once." error={error?.field === "emails" ? error.message : undefined}><textarea rows={3} value={emails} onChange={(e) => { setEmails(e.target.value); setDone(""); }} /></Field>
    <AccountField from={accounts} emails={n || 1} />{error?.field !== "emails" && <ErrorNote error={error} />}
      <div className="row"><Button main busy={busy} disabled={!accounts.chosen || !n} onClick={send}>{n > 1 ? `Send ${count(n)} invitations` : "Send invitation"}</Button><span className="small muted">{n ? `Uses ${count(n)} ${n === 1 ? "email" : "emails"}. ` : ""}The email has the date as a calendar file (.ics).</span></div>
    {done && <Note kind="ok"><span>{done}</span></Note>}</section>;
}
