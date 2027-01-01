"use client";
import Link from "next/link";
import { useState } from "react";
import { Button, Confirm, Empty, ErrorNote, Head, Load, Note, Status } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { count, dateTime } from "@/lib/format";

const CHECKS: [string, string][] = [["spf", "SPF"], ["dkim", "DKIM"], ["dmarc", "DMARC"]];

export default function Accounts() {
  const from = useApi<any[]>("/smtp", 15000);
  return <><Head title="Email accounts" sub="Everything you send goes out from these addresses, through your own provider."><Link className="btn btn--main" href="/app/email-accounts/new">Connect account</Link></Head>
    <Load from={from}>{(rows) => rows.length ? <>{rows.map((a) => <Account key={a.id} a={a} reload={from.reload} />)}</>
      : <Empty title="No email account yet"><p className="muted">You need the server name, username and password from your email provider.</p></Empty>}</Load></>;
}

function Account({ a, reload }: { a: any; reload: () => void }) {
  const { busy, error, run } = useAction(), [asked, setAsked] = useState(false);
  return <section className="section">
    <div className="row row--between"><div><h2>{a.label}</h2><p className="muted wrap">{a.from_email}</p></div><Status of={a.status} /></div>
    {a.status === "failed" && <Note kind="error"><span className="wrap">{a.status_detail}</span></Note>}
    {a.paused_until && <Note kind="warn"><span>{a.pause_reason === "daily limit" ? "The daily limit was reached" : "The server could not be reached"}. Sending starts again {dateTime(a.paused_until)}.</span></Note>}
    <dl className="facts">
      <div><dt>Sent today</dt><dd>{count(a.sent_today)} of {count(a.today_limit)}</dd></div>
      <div><dt>Waiting</dt><dd>{count(a.waiting)}</dd></div>
      {CHECKS.map(([k, name]) => <div key={k}><dt>{name}</dt><dd><Status of={a[k]} /></dd></div>)}
      <div><dt>Bounce inbox</dt><dd><Status of={a.imap_status} /></dd></div>
    </dl>
    {a.imap_status === "failed" && <Note kind="error"><span className="wrap">The bounce inbox could not be opened: {a.imap_detail}</span></Note>}
    {a.status === "ok" && !a.verified && <Unverified a={a} />}
    {(a.verified || a.fixed_limit) && !a.paused_until && a.limit_reached && <Note><span>Today’s limit is used. New emails go out tomorrow. Appointment reminders still go out on time.</span></Note>}
    {a.needs_bounce_inbox && <Note><span>Your daily limit cannot grow yet, because Clivoy cannot see which emails bounce.</span><Link className="btn" href={`/app/email-accounts/${a.id}`}>Connect the bounce inbox</Link></Note>}
    <ErrorNote error={error} />
    <div className="row"><Button busy={busy && asked} onClick={() => { setAsked(true); run(async () => { await api("POST", `/smtp/${a.id}/test`); reload(); }).then(() => setAsked(false)); }}>{a.verified || a.status !== "ok" ? "Test now" : "Check again"}</Button>
      <Link className="btn" href={`/app/email-accounts/${a.id}`}>Change</Link>
      <Confirm danger label="Remove" question="Remove this account?" yes="Remove" onYes={() => run(async () => { await api("DELETE", `/smtp/${a.id}`); reload(); })} />
      {a.tested_at && <span className="small muted">Last tested {dateTime(a.tested_at)}</span>}</div>
  </section>;
}

const PROBLEMS: Record<string, string> = {
  "no inbox": "Clivoy cannot check this address yet. We are setting up the checks on our side.",
  "not sent": "Your server did not accept our check email. Press Check again.",
  "not arrived": "Our check email did not arrive. Press Check again.",
  "no result": "The check did not give a result. Press Check again, and contact us if this stays.",
};

/** Why the limit is low, and the exact records to add. */
function Unverified({ a }: { a: any }) {
  return <Note kind="warn"><div className="stack">
    <div className="stack stack--tight"><p><strong>{a.fixed_limit ? "SPF, DKIM and DMARC do not all pass yet, so some emails can land in spam." : `This address can send ${count(a.today_limit)} emails a day until SPF, DKIM and DMARC pass.`}</strong> They show other mail servers that your emails are real.</p>
      {a.check_waiting ? <p>We sent a check email. The result takes a few minutes.</p> : a.check_problem ? <p>{PROBLEMS[a.check_problem]}</p> : null}
      {a.limit_reached && !a.fixed_limit && <p>Today’s limit is used. New emails go out tomorrow. Appointment reminders still go out on time.</p>}
      {a.free_address && !a.check_waiting && !a.check_problem && <p>This is a free address, so you cannot change its DNS. Use your provider’s own server, such as smtp.gmail.com for Gmail, or connect an address on your own domain.</p>}</div>
    {a.dns_fixes.length > 0 && <p>Add these where you manage your domain, then press Check again. Changes can take a few hours.</p>}
    {a.dns_fixes.map((f: any) => <div key={f.check} className="stack stack--tight"><h3>{CHECKS.find(([k]) => k === f.check)![1]}</h3><p>{f.text}</p>
      {f.remove.length > 0 && <p className="small muted wrap">You have now: {f.remove.join(" and ")}</p>}
      {f.records.map((r: any) => <dl key={r.name} className="record"><div><dt>Type</dt><dd>{r.type}</dd></div><div><dt>Name</dt><dd>{r.name}</dd><dd className="sub">{r.full_name}</dd></div>
        <div><dt>Value</dt><dd><code>{r.value}</code></dd></div><Copy text={r.value} /></dl>)}</div>)}
  </div></Note>;
}

function Copy({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return <Button onClick={() => { navigator.clipboard.writeText(text).then(() => setDone(true), () => {}); }}>{done ? "Copied" : "Copy value"}</Button>;
}
