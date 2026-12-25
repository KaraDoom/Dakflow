"use client";
import Link from "@/components/link";
import { useState } from "react";
import { Button, Confirm, Empty, ErrorNote, Head, Load, Note, Status } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { count, dateTime } from "@/lib/format";

const CHECKS = [["spf", "SPF", "It lists who may send email for your domain."], ["dkim", "DKIM", "It signs your emails so they can be verified."], ["dmarc", "DMARC", "It tells providers what to do with fake emails."]];

export default function Accounts() {
  const from = useApi<any[]>("/smtp", 15000);
  return <><Head title="Email accounts" sub="Invoices are sent from these addresses, through your own provider."><Link className="btn btn--main" href="/app/email-accounts/new">Connect account</Link></Head>
    <Load from={from}>{(rows) => rows.length ? <>{rows.map((a) => <Account key={a.id} a={a} reload={from.reload} />)}</>
      : <Empty title="No email account yet"><p className="muted">You need the server name, username and password from your email provider.</p></Empty>}</Load></>;
}

function Account({ a, reload }: { a: any; reload: () => void }) {
  const { busy, error, run } = useAction(), [asked, setAsked] = useState(false);
  const weak = a.checked_at && CHECKS.some(([k]) => a[k] === "missing" || a[k] === "invalid");
  return <section className="section">
    <div className="row row--between"><div><h2>{a.label}</h2><p className="muted wrap">{a.from_email}</p></div><Status of={a.status} /></div>
    {a.status === "failed" && <Note kind="error"><span className="wrap">{a.status_detail}</span></Note>}
    {a.paused_until && <Note kind="warn"><span>{a.pause_reason === "daily limit" ? "The daily limit was reached" : "The server could not be reached"}. Sending starts again {dateTime(a.paused_until)}.</span></Note>}
    <dl className="facts">
      <div><dt>Sent today</dt><dd>{count(a.sent_today)} of {count(a.daily_limit)}</dd></div>
      <div><dt>Waiting</dt><dd>{count(a.waiting)}</dd></div>
      {CHECKS.map(([k, name]) => <div key={k}><dt>{name}</dt><dd><Status of={a[k]} /></dd></div>)}
      <div><dt>Bounce inbox</dt><dd><Status of={a.imap_status} /></dd></div>
    </dl>
    {a.imap_status === "failed" && <Note kind="error"><span className="wrap">The bounce inbox could not be opened: {a.imap_detail}</span></Note>}
    {weak && <Note kind="warn"><div className="stack stack--tight"><p>Your domain set-up is not complete, so emails may land in spam. Ask your domain or email provider to add:</p>
      <ul>{CHECKS.filter(([k]) => a[k] === "missing" || a[k] === "invalid").map(([k, name, why]) => <li key={k}>{name}. {why}</li>)}</ul></div></Note>}
    <ErrorNote error={error} />
    <div className="row"><Button busy={busy && asked} onClick={() => { setAsked(true); run(async () => { await api("POST", `/smtp/${a.id}/test`); reload(); }).then(() => setAsked(false)); }}>Test now</Button>
      <Link className="btn" href={`/app/email-accounts/${a.id}`}>Change</Link>
      <Confirm danger label="Remove" question="Remove this account?" yes="Remove" onYes={() => run(async () => { await api("DELETE", `/smtp/${a.id}`); reload(); })} />
      {a.tested_at && <span className="small muted">Last tested {dateTime(a.tested_at)}</span>}</div>
  </section>;
}
