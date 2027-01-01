"use client";
import { useState } from "react";
import { Button, Confirm, ErrorNote, Field, Head, Load, Note, Status, Password } from "@/components/ui";
import { Copy } from "@/components/send";
import { ApiError, api, useAction, useApi } from "@/lib/api";
import { dateTime } from "@/lib/format";

export default function SetUp() {
  const from = useApi("/admin/services");
  return <><Head title="Set-up" sub="What Clivoy itself needs to work. Each part is tested before it is saved." />
    <Load from={from}>{(d) => <>
      {d.mail_problem && <Note kind="error"><span className="wrap"><strong>Clivoy’s last email failed, {dateTime(d.mail_problem_at)}.</strong> {d.mail_problem}</span></Note>}
      <Part d={d} group="email" title="Clivoy’s own email" about="Sends password links, warnings, new applications and the emails you write." test="Save and send a test" done="Saved. A test email was sent to" reload={from.reload}>{(on, wrong, set, f) => <>
        <div className="two"><Field label="Send from" error={wrong("system_from_email")}><input {...on("system_from_email")} type="email" autoComplete="off" /></Field>
          <Field label="Your own address" error={wrong("admin_notify_email")} help="Gets new applications, abuse reports and the test."><input {...on("admin_notify_email")} type="email" autoComplete="off" /></Field></div>
        <Field label="Server (SMTP)" error={wrong("system_smtp_host")}><input {...on("system_smtp_host")} autoCapitalize="none" autoComplete="off" /></Field>
        <div className="two"><Field label="Security" error={wrong("system_smtp_security")}><select value={f.system_smtp_security} onChange={(e) => set({ system_smtp_security: e.target.value, ...(e.target.value === "none" ? {} : { system_smtp_port: e.target.value === "ssl" ? "465" : "587" }) })}>
          <option value="ssl">SSL (port 465)</option><option value="starttls">STARTTLS (port 587)</option>{d.test_copy && <option value="none">None (local testing)</option>}</select></Field>
          <Field label="Port" error={wrong("system_smtp_port")}><input {...on("system_smtp_port")} inputMode="numeric" /></Field></div>
        <Field label="Username" error={wrong("system_smtp_username")}><input {...on("system_smtp_username")} autoCapitalize="none" autoComplete="off" /></Field>
        <Secret label="Password" name="system_smtp_password" on={on} wrong={wrong} saved={d.groups.email.has_secret} /></>}</Part>
      <Part d={d} group="booking" title="Online booking" about="Booking pages stay closed for every customer until these two free Cloudflare Turnstile keys are saved. They keep robots out." test="Save and test" done="Saved. Customers can now open their booking pages." reload={from.reload}>{(on, wrong) => <>
        <p className="help">Get them at <a href="https://dash.cloudflare.com/?to=/:account/turnstile" target="_blank" rel="noreferrer">Cloudflare Turnstile</a>: press Add widget, enter your Clivoy domain, and copy both keys.</p>
        <Field label="Site key" error={wrong("turnstile_site_key")}><input {...on("turnstile_site_key")} autoCapitalize="none" autoComplete="off" /></Field>
        <Secret label="Secret key" name="turnstile_secret_key" on={on} wrong={wrong} saved={d.groups.booking.has_secret} /></>}</Part>
      <Part d={d} group="inbox" title="Check inbox" about="Clivoy reads here whether a customer’s address passes SPF, DKIM and DMARC. Without it, every address stays at 10 emails a day, except for customers with your own fixed number." test="Save and test" done="Saved. Clivoy can open the inbox." reload={from.reload}>{(on, wrong) => <>
        <p className="help">Use a new Gmail address that you use for nothing else, with an <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer">app password</a>.</p>
        <Field label="Inbox address" error={wrong("check_inbox_email")}><input {...on("check_inbox_email")} type="email" autoComplete="off" /></Field>
        <Secret label="App password" name="check_inbox_password" on={on} wrong={wrong} saved={d.groups.inbox.has_secret} />
        <details><summary>Not a Gmail address?</summary><div className="form">
          <div className="two"><Field label="Inbox server (IMAP)" error={wrong("check_inbox_imap_host")}><input {...on("check_inbox_imap_host")} autoCapitalize="none" autoComplete="off" /></Field>
            <Field label="Inbox port" error={wrong("check_inbox_imap_port")}><input {...on("check_inbox_imap_port")} inputMode="numeric" /></Field></div>
          <Field label="Inbox username" optional help="Only if it is not the address." error={wrong("check_inbox_username")}><input {...on("check_inbox_username")} autoCapitalize="none" autoComplete="off" /></Field>
          <Field label="Name in Authentication-Results" help="The first word after “Authentication-Results:” in an email this inbox received." error={wrong("check_inbox_auth_server")}><input {...on("check_inbox_auth_server")} autoCapitalize="none" autoComplete="off" /></Field></div></details></>}</Part>
      {OUTSIDE.map((o) => <Part key={o.group} d={d} group={o.group} title={o.title} about={o.about} test="Save and test" done="Saved. Customers can now connect their account." reload={from.reload}>{(on, wrong) => <>
        <p className="help">Make the keys at <a href={o.at} target="_blank" rel="noreferrer">{o.place}</a>. Enter this address there as the redirect URL:</p>
        <pre className="code">{d.addresses[o.group]}</pre><div><Copy text={d.addresses[o.group]} label="Copy address" /></div>
        <Field label={o.id} error={wrong(`${o.group}_client_id`)}><input {...on(`${o.group}_client_id`)} autoCapitalize="none" autoComplete="off" /></Field>
        <Secret label={o.secret} name={`${o.group}_client_secret`} on={on} wrong={wrong} saved={d.groups[o.group].has_secret} /></>}</Part>)}
    </>}</Load></>;
}

const OUTSIDE = [
  { group: "google", title: "Google Calendar and Meet", about: "Lets customers connect their Google Calendar. Until Google has checked Clivoy, at most 100 people can connect, and they see a warning first.", at: "https://console.cloud.google.com/auth/clients", place: "Google Cloud", id: "Client ID", secret: "Client secret" },
  { group: "microsoft", title: "Outlook and Teams", about: "Lets customers connect their Outlook calendar. Teams links need Microsoft 365 for work or school.", at: "https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade", place: "Microsoft Entra", id: "Application (client) ID", secret: "Client secret value" },
  { group: "zoom", title: "Zoom", about: "Lets customers get a new Zoom meeting for each booking. Until Zoom has approved Clivoy, only people in your own Zoom account can connect.", at: "https://marketplace.zoom.us/user/build", place: "Zoom App Marketplace", id: "Client ID", secret: "Client secret" },
] as const;

type Inputs = (k: string) => { value: string; onChange: (e: any) => void };
type Wrong = (k: string) => string | undefined;
const SECRET = { email: "system_smtp_password", booking: "turnstile_secret_key", inbox: "check_inbox_password", google: "google_client_secret", microsoft: "microsoft_client_secret", zoom: "zoom_client_secret" };
const GMAIL: Record<string, string> = { check_inbox_imap_host: "imap.gmail.com", check_inbox_imap_port: "993", check_inbox_auth_server: "mx.google.com" };

function Part({ d, group, title, about, test, done, reload, children }: { d: any; group: keyof typeof SECRET; title: string; about: string; test: string; done: string; reload: () => Promise<void>;
  children: (on: Inputs, wrong: Wrong, set: (v: Record<string, string>) => void, f: Record<string, string>) => React.ReactNode }) {
  const g = d.groups[group], { busy, error, run } = useAction(), [ok, setOk] = useState("");
  const first = () => ({ ...Object.fromEntries(Object.entries(g.values).map(([k, v]) => [k, String(v || GMAIL[k] || "")])), [SECRET[group]]: "" }) as Record<string, string>;
  const [f, setF] = useState(first), set = (v: Record<string, string>) => { setOk(""); setF({ ...f, ...v }); };
  const on: Inputs = (k) => ({ value: f[k] ?? "", onChange: (e) => set({ [k]: e.target.value }) });
  const wrong: Wrong = (k) => error?.field === k ? error.message : undefined;
  const body = () => Object.fromEntries(Object.entries(f).map(([k, v]) => {
    if (!k.endsWith("_port")) return [k, v];
    if (!/^\d+$/.test(v.trim())) throw new ApiError("Use a number.", 422, k);
    return [k, Number(v)];
  }));
  return <form className="section" noValidate onSubmit={(e) => { e.preventDefault(); setOk(""); run(async () => {
    await api("PUT", `/admin/services/${group}`, body()); setF({ ...f, [SECRET[group]]: "" }); setOk(group === "email" ? `${done} ${f.admin_notify_email}.` : done); await reload(); }); }}>
    <div className="row row--between"><h2>{title}</h2><Status of={g.ready ? "ok" : "missing"} word={g.ready ? "Set up" : "Not set up"} /></div>
    <p className="muted">{about}</p>
    <div className="form">{children(on, wrong, set, f)}
      <ErrorNote error={error} />{ok && <Note kind="ok"><span>{ok}</span></Note>}
      <div className="row"><Button main type="submit" busy={busy}>{test}</Button>
        {g.from_panel && <Confirm busy={busy} label="Use the .env file again" question="This removes what you saved here." yes="Use the file" onYes={() => run(async () => { await api("DELETE", `/admin/services/${group}`); location.reload(); })} />}</div></div>
  </form>;
}

function Secret({ label, name, on, wrong, saved }: { label: string; name: string; on: Inputs; wrong: Wrong; saved: boolean }) {
  return <Field label={label} error={wrong(name)} help={saved ? "Leave empty to keep the saved one. It is never shown." : "Stored encrypted and never shown again."}><Password {...on(name)} autoComplete="new-password" /></Field>;
}
