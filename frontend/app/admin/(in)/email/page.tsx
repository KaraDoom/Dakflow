"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, Confirm, ErrorNote, Field, Head, Load, Note, Pager, Table, useQuery } from "@/components/ui";
import { api, useAction, useApi, useKey } from "@/lib/api";
import { count, dateTime } from "@/lib/format";

const people = (n: number) => `${count(n)} ${n === 1 ? "customer" : "customers"}`;

export default function WriteEmail() {
  const q = useQuery(), router = useRouter(), from = useApi("/admin/services"), all = useApi(`/admin/announcements?p=${q.page}`, 15000), { busy, error, run, clear } = useAction(), [id] = useKey();
  const [f, setF] = useState({ to: q.get("to"), subject: "", message: "" }), [who, setWho] = useState("one"), [sent, setSent] = useState("");
  const on = (k: keyof typeof f) => ({ value: f[k], onChange: (e: any) => { setSent(""); setF({ ...f, [k]: e.target.value }); } });
  const wrong = (k: string) => error?.field === k ? error.message : undefined;
  const one = (to: string, keep: boolean) => run(async () => { await api("POST", "/admin/email", { ...f, to }); setSent(to); if (!keep) setF({ to: f.to, subject: "", message: "" }); });
  const everyone = () => run(async () => { const r = await api("POST", "/admin/announcements", { id, subject: f.subject, message: f.message, news: who === "news" }); router.push(`/admin/email/${r.id}`); });
  const written = !!f.subject.trim() && !!f.message.trim(), n = all.data ? (who === "news" ? all.data.news_readers : all.data.customers) : 0;
  return <><Head title="Write email" sub="Write to one person, or to all your customers at once." />
    <Load from={from}>{(d) => { const mail = d.groups.email; return !mail.ready ? <Note kind="warn"><span>Set up Clivoy’s own email first.</span><Link className="btn" href="/admin/set-up">Open set-up</Link></Note>
      : <form className="form" noValidate onSubmit={(e) => { e.preventDefault(); if (who === "one") one(f.to, false); }}>
        <dl className="facts"><div><dt>Send from</dt><dd>{mail.values.system_from_email}</dd><dd className="sub"><Link href="/admin/set-up">Change</Link></dd></div></dl>
        <Field label="Send to" help={who === "one" ? undefined : who === "news" ? "Leaves out customers who stopped your news. Each email has a link to stop them." : "For things every customer must know, such as new prices or planned work. Nobody can opt out of these."}>
          <select value={who} onChange={(e) => { setSent(""); clear(); setWho(e.target.value); }}><option value="one">One person</option><option value="notice">All customers, a notice about the service</option><option value="news">All customers, news or an offer</option></select></Field>
        {who === "one" && <Field label="To" error={wrong("to")}><input {...on("to")} type="email" autoComplete="off" /></Field>}
        <Field label="Subject" error={wrong("subject")}><input {...on("subject")} maxLength={200} autoComplete="off" /></Field>
        <Field label="Message" error={wrong("message")}><textarea {...on("message")} rows={9} maxLength={5000} /></Field>
        {error && (!error.field || who !== "one" && error.field === "to") && <ErrorNote error={error} />}{sent && <Note kind="ok"><span>The mail server accepted your email to {sent}.</span></Note>}
        {who === "one" ? <div><Button main type="submit" busy={busy} disabled={!f.to.trim() || !written}>Send email</Button></div>
          : !all.data ? <Load from={all}>{() => null}</Load> : !n ? <Note><span>There is no active customer to send this to yet.</span></Note>
          : !written ? <p className="small muted">This goes to {people(n)}, each in their own email. Suspended accounts are left out.</p>
          : <><div className="row"><Button busy={busy} onClick={() => one(mail.values.admin_notify_email, true)}>Send me a test</Button><Confirm key={who} busy={busy} label={`Send to ${people(n)}`} question="This cannot be taken back." yes={`Yes, send to ${people(n)}`} onYes={everyone} /></div>
            <p className="small muted">They go out one by one, about 6 a minute. Suspended accounts are left out.</p></>}
        {who === "one" && <p className="small muted">To send an invoice or proposal for a customer from their own address, open their account from the customer’s page.</p>}</form>; }}</Load>
    {all.data?.rows.length > 0 && <section className="section"><h2>Sent to all customers</h2><Table caption="Emails to all customers" rows={all.data.rows} columns={[
      { label: "Email", main: true, cell: (r: any) => <><Link href={`/admin/email/${r.id}`}>{r.subject}</Link><span className="sub">{dateTime(r.at)}{r.paused && ", waiting for you"}</span></> },
      { label: "Accepted by server", cell: (r: any) => <span className="fig">{count(r.counts.accepted)}</span> }, { label: "Waiting", cell: (r: any) => <span className="fig">{count(r.counts.waiting)}</span> },
      { label: "Problems", cell: (r: any) => <span className="fig">{count(r.counts.failed + r.counts.unknown)}</span> }]} /><Pager more={all.data.more} /></section>}</>;
}
