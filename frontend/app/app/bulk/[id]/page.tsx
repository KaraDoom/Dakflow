"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Addresses, people, queuedText } from "@/components/addresses";
import { EmailResult } from "@/components/emails";
import { MailingCard } from "@/components/mailing";
import { AccountField, useAccounts } from "@/components/send";
import { Button, ErrorNote, Head, Load, Note, Table } from "@/components/ui";
import { api, useAction, useApi, useKey } from "@/lib/api";
import { count, dateTime } from "@/lib/format";

export default function Mailing() {
  const { id } = useParams<{ id: string }>(), from = useApi(`/mailings/${id}`, 8000);
  return <Load from={from}>{(d) => <>
    <Head title={d.subject} sub={`Written ${dateTime(d.at)}`} back={["/app/bulk", "Back to bulk sending"]} />
    <div className="pair">
      <div className="stack">
        <dl className="facts">{[["Accepted by server", d.counts.accepted], ["Waiting", d.counts.waiting], ["Not sent or unclear", d.counts.failed], ["Bounced", d.counts.bounced]].map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{count(v)}</dd></div>)}</dl>
        <p className="small muted">Emails go out one by one, a few seconds apart, and within your daily limit. You can close this page.</p>
        <More id={id} reload={from.reload} />
      </div>
      <MailingCard m={d} />
    </div>
    <section className="section"><h2>Each email</h2><Table caption="Emails" rows={d.sends} columns={[
      { label: "To", main: true, cell: (r: any) => r.to }, { label: "Result", cell: (r: any) => <EmailResult send={r} onChange={from.reload} /> }]} /></section>
  </>}</Load>;
}

function More({ id, reload }: { id: string; reload: () => Promise<void> }) {
  const accounts = useAccounts(), { busy, error, run } = useAction(), [key, renew] = useKey(), [open, setOpen] = useState(false), [emails, setEmails] = useState(""), [done, setDone] = useState(""), n = people(emails);
  const send = () => run(async () => { const r = await api("POST", `/mailings/${id}/send`, { key, smtp_account_id: accounts.chosen, emails }); renew(); setEmails(""); setOpen(false); setDone(queuedText(r)); await reload(); });
  return <section className="stack">{done && <Note kind="ok"><span>{done}</span></Note>}
    {open ? <><h2>Send it to more people</h2><Addresses label="Email addresses" value={emails} onChange={setEmails} error={error?.field === "emails" ? error.message : undefined} />
      <AccountField from={accounts} emails={n || 1} />{error?.field !== "emails" && <ErrorNote error={error} />}
      <div className="row"><Button main busy={busy} disabled={!accounts.chosen || !n} onClick={send}>{n > 1 ? `Send to ${count(n)} people` : "Send"}</Button><Button onClick={() => setOpen(false)}>Go back</Button></div></>
      : <div><Button onClick={() => { setDone(""); setOpen(true); }}>Send it to more people</Button></div>}</section>;
}
