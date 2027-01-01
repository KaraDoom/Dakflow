"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { NEW_PAYMENT, PaymentFields, paymentBody } from "@/components/payment";
import { PaymentTable } from "@/components/payments";
import { Meter } from "@/components/usage";
import { Button, Confirm, Empty, ErrorNote, Field, Head, Load, Note, Status } from "@/components/ui";
import { api, useAction, useApi, useKey } from "@/lib/api";
import { count, date, dateTime } from "@/lib/format";

export default function Customer() {
  const { id } = useParams<{ id: string }>(), from = useApi(`/admin/customers/${id}`);
  return <Load from={from}>{(d) => <Details d={d} reload={from.reload} />}</Load>;
}

function Details({ d, reload }: { d: any; reload: () => Promise<void> }) {
  const [limit, setLimit] = useState(String(d.fixed_limit ?? "")), [pay, setPay] = useState<any>(null), [key, renew] = useKey(), [done, setDone] = useState("");
  const act = useAction(), paying = useAction(), router = useRouter();
  const open = (path = "/app") => act.run(async () => { await api("POST", `/admin/customers/${d.id}/open`); router.push(path); });
  const change = (body: any, message: string) => act.run(async () => { await api("PUT", `/admin/customers/${d.id}`, body); setDone(message); await reload(); });
  return <>
    <Head title={d.name} sub={d.login_email} back={["/admin/customers", "Back to customers"]}><Status of={d.status} /><Link className="btn" href={`/admin/email?to=${encodeURIComponent(d.login_email)}`}>Write email</Link><Button main busy={act.busy} onClick={() => open()}>Open their account</Button></Head>
    <ErrorNote error={act.error} />{done && <Note kind="ok"><span>{done}</span></Note>}
    <div className="split">
      <div className="stack">
        <dl className="facts">{[["Contact", d.contact_name], ["Phone", d.phone], ["Address", d.address], ["Customer since", date(d.created_at)], ["Plan", d.usage.plan_name ? `${d.usage.plan_name}, until ${date(d.usage.plan_ends_at)}` : "Not active"],
          ["Next plan", d.upcoming.map((x: any) => `${x.plan} from ${date(x.starts_at)}`).join(", ")]].filter(([, v]) => v).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
        <h2>Payments</h2>
        {pay ? <form className="form" noValidate onSubmit={(e) => { e.preventDefault(); paying.run(async () => {
          await api("POST", `/admin/customers/${d.id}/payments`, { ...paymentBody(pay), key }); renew(); setPay(null); setDone("Payment recorded."); await reload(); }); }}>
          <PaymentFields value={pay} onChange={setPay} error={paying.error} /><ErrorNote error={paying.error} />
          <div className="row"><Button main type="submit" busy={paying.busy}>Record payment</Button><Button onClick={() => setPay(null)}>Go back</Button></div></form>
          : <div><Button onClick={() => { setDone(""); setPay({ ...NEW_PAYMENT }); }}>Record a payment</Button></div>}
        <PaymentTable rows={d.payments} undo={(id) => act.run(async () => { await api("POST", `/admin/payments/${id}/undo`); setDone("The payment is undone."); await reload(); })} />
        <div className="row row--between"><h2>Email accounts (SMTP)</h2><Button busy={act.busy} onClick={() => open("/app/email-accounts/new")}>Connect account</Button></div>
        {d.accounts.length ? d.accounts.map((a: any) => <Account key={a.id} a={a} busy={act.busy} open={open} />) : <Empty title="None connected yet" />}
      </div>
      <div className="stack">
        <h2>Usage</h2><Meter usage={d.usage} />
        <h2>Features</h2>
        <ul className="steps">{FEATURES.map(([k, name]) => <li key={k}><span>{name}<span className="sub">{d.features[k] ? "On" : "Off"}</span></span>
          {d.features[k] ? <Confirm danger busy={act.busy} label="Turn off" question={STOPS[k] ?? `They cannot use ${name.toLowerCase()}. Nothing is deleted.`} yes="Turn off" onYes={() => change({ features: { [k]: false } }, `${name} turned off.`)} />
            : <Button busy={act.busy} onClick={() => change({ features: { [k]: true } }, `${name} turned on.`)}>Turn on</Button>}</li>)}
          <li><span className="wrap">Online booking<span className="sub">{d.booking.open ? <a href={d.booking.url} target="_blank" rel="noreferrer">Open to clients</a> : `Closed. ${WHY[d.booking.missing[0]]}`}</span></span>
            {d.booking.missing[0] === "booking_off" ? <Button busy={act.busy} onClick={() => change({ features: { booking: true } }, "Online booking turned on.")}>Turn on</Button> : d.booking.missing[0] === "keys" ? <Link className="btn" href="/admin/set-up">Set it up</Link> : ["service", "customer"].includes(d.booking.missing[0]) || d.booking.open ? <><Button busy={act.busy} onClick={() => open("/app/appointments/settings")}>Booking settings</Button><Confirm danger busy={act.busy} label="Turn off" question={STOPS.booking} yes="Turn off" onYes={() => change({ features: { booking: false } }, "Online booking turned off.")} /></>
              : d.booking.missing[0] === "taken_down" && <Link className="btn" href="/admin/abuse">Abuse reports</Link>}</li></ul>
        <h2>Daily sending limit</h2>
        <form className="stack" onSubmit={(e) => { e.preventDefault(); change({ daily_limit: limit === "" ? null : Number(limit) }, "Daily limit saved."); }}>
          <Field label="Emails a day" help={`Leave empty for automatic: 10 a day until SPF, DKIM and DMARC pass, then it grows while few emails bounce. Your own number always counts, but without those checks emails can land in spam. Now ${count(d.daily_limit)} a day, ${count(d.sent_today)} sent today.${d.needed_per_day > d.daily_limit ? ` This plan needs about ${d.needed_per_day} a day to use every email.` : ""}`}><input inputMode="numeric" placeholder="Automatic" value={limit} onChange={(e) => setLimit(e.target.value)} /></Field>
          <div><Button type="submit" busy={act.busy} disabled={!/^\d*$/.test(limit) || limit === String(d.fixed_limit ?? "")}>Save limit</Button></div></form>
        <h2>Account</h2>
        {!d.signed_up && <p className="small muted">They have not set a password yet.</p>}
        <div className="row"><Button busy={act.busy} onClick={() => act.run(async () => { await api("POST", `/admin/customers/${d.id}/password-link`); setDone(`A new password link was emailed to ${d.login_email}.`); })}>Email a password link</Button>
          {d.status === "active" ? <Confirm danger busy={act.busy} label="Suspend account" question="Sending stops at once." yes="Suspend" onYes={() => change({ status: "suspended" }, "The account is suspended.")} />
            : <Button busy={act.busy} onClick={() => change({ status: "active" }, "The account is active again.")}>Make active again</Button>}</div>
        <Contact d={d} onSaved={async (text) => { setDone(text); await reload(); }} />
        <Delete d={d} />
      </div>
    </div></>;
}

const FEATURES: [string, string][] = [["proposals", "Proposals"], ["invoices", "Invoices"], ["appointments", "Appointments"], ["invitations", "Invitations"], ["bulk", "Bulk sending"]];
/** What stops when it is off. Nothing is deleted. */
const STOPS: Record<string, string> = { bulk: "They can only send one at a time, without file uploads.", booking: "Clients cannot book by themselves." };
const WHY: Record<string, string> = { keys: "The Cloudflare keys are missing in Set-up.", off: "Appointments are turned off.", booking_off: "You turned it off.", suspended: "The account is suspended.", taken_down: "You took the page down.",
  service: "They have not added a service.", customer: "It is not switched on in their booking settings." };
const SECURITY: Record<string, string> = { ssl: "SSL", starttls: "STARTTLS", none: "none" };

function Contact({ d, onSaved }: { d: any; onSaved: (text: string) => Promise<void> }) {
  const { busy, error, run } = useAction(), [f, setF] = useState({ contact_name: d.contact_name, login_email: d.login_email });
  const same = f.contact_name.trim() === d.contact_name && f.login_email.trim().toLowerCase() === d.login_email;
  return <form className="stack" noValidate onSubmit={(e) => { e.preventDefault(); run(async () => {
    const r = await api("PUT", `/admin/customers/${d.id}/contact`, f), moved = f.login_email.trim().toLowerCase() !== d.login_email;
    await onSaved(!moved ? "Contact saved." : r.signed_up ? "Sign-in email changed. Their password stays the same." : "Sign-in email changed. Now email them a password link."); }); }}>
    <Field label="Contact person"><input value={f.contact_name} onChange={(e) => setF({ ...f, contact_name: e.target.value })} autoComplete="off" /></Field>
    <Field label="Sign-in email" help="Changing it signs them out. They then sign in with the new email." error={error?.field === "login_email" ? error.message : undefined}><input type="email" value={f.login_email} onChange={(e) => setF({ ...f, login_email: e.target.value })} autoComplete="off" /></Field>
    {error?.field !== "login_email" && <ErrorNote error={error} />}
    <div><Button type="submit" busy={busy} disabled={same}>Save contact</Button></div></form>;
}

function Delete({ d }: { d: any }) {
  const { busy, error, run } = useAction(), router = useRouter(), [name, setName] = useState(""), [open, setOpen] = useState(false);
  return <section className="section"><h2>Delete this customer</h2>
    <p className="small muted">For a customer who leaves or asks for it. It deletes their sign-in, email accounts, invoices, appointments, invitations and everything else. Only their name and payments stay, for your accounts.</p>
    {open ? <form className="stack" noValidate onSubmit={(e) => { e.preventDefault(); run(async () => { await api("POST", `/admin/customers/${d.id}/delete`, { name }); router.replace("/admin/customers"); }); }}>
      <Field label={`Type “${d.name}” to delete it for good`} help="This cannot be undone." error={error?.field === "name" ? error.message : undefined}><input value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" /></Field>
      {error?.field !== "name" && <ErrorNote error={error} />}
      <div className="row"><Button danger type="submit" busy={busy} disabled={!name.trim()}>Delete for good</Button><Button onClick={() => setOpen(false)}>Go back</Button></div></form>
      : <div><Button danger onClick={() => setOpen(true)}>Delete customer</Button></div>}</section>;
}

/** Everything about one connected address, except its passwords. */
function Account({ a, busy, open }: { a: any; busy: boolean; open: (path: string) => void }) {
  return <section className="section">
    <div className="row row--between"><div><h3>{a.label}</h3><p className="muted wrap">{a.from_name}, {a.from_email}</p></div><Status of={a.status} /></div>
    {a.status === "failed" && <Note kind="error"><span className="wrap">{a.status_detail}</span></Note>}
    {a.paused_until && <Note kind="warn"><span>Paused: {a.pause_reason}. Starts again {dateTime(a.paused_until)}.</span></Note>}
    <dl className="facts">{([["Server", a.host], ["Port", a.port], ["Security", SECURITY[a.security]], ["Username", a.username || "None"], ["Provider’s daily limit", count(a.daily_limit)],
      ["Sent today", `${count(a.sent_today)} of ${count(a.today_limit)}`], ["Waiting", count(a.waiting)], ["SPF", <Status of={a.spf} />], ["DKIM", <Status of={a.dkim} />], ["DMARC", <Status of={a.dmarc} />],
      ["Bounce inbox", a.imap_host ? `${a.imap_host}, port ${a.imap_port}` : "Not connected"], ["Last tested", a.tested_at ? dateTime(a.tested_at) : "Never"]] as [string, React.ReactNode][]).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
    {a.imap_status === "failed" && <Note kind="error"><span className="wrap">The bounce inbox could not be opened: {a.imap_detail}</span></Note>}
    <div className="row"><Button busy={busy} onClick={() => open(`/app/email-accounts/${a.id}`)}>Change</Button><Button busy={busy} onClick={() => open("/app/email-accounts")}>Test or remove</Button></div>
  </section>;
}
