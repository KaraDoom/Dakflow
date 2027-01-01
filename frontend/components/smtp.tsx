"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, ErrorNote, Field, Note } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";

const START = { label: "", from_name: "", from_email: "", host: "", port: "465", security: "ssl", username: "", password: "", daily_limit: "200",
  imap_host: "", imap_port: "993", imap_username: "", imap_password: "" };

export function SmtpForm({ start }: { start?: any }) {
  const router = useRouter(), { busy, error, run } = useAction();
  const [f, setF] = useState<any>({ ...START, ...start }), [inbox, setInbox] = useState(!!start?.imap_host);
  const on = (k: string) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const wrong = (k: string) => error?.field === k ? error.message : undefined;
  const kept = start ? "Leave empty to keep the saved password. It is never shown." : "Stored encrypted and never shown again.";
  const me = useApi("/me");
  const save = (e: React.FormEvent) => { e.preventDefault(); run(async () => {
    const body: any = {};
    for (const k of Object.keys(START)) body[k] = f[k];
    if (!inbox) Object.assign(body, { imap_host: "", imap_username: "", imap_password: "", imap_port: 993 });
    for (const k of ["port", "daily_limit", "imap_port"]) body[k] = Number(body[k]);
    const id = start ? (await api("PUT", `/smtp/${start.id}`, body), start.id) : (await api("POST", "/smtp", body)).id;
    await api("POST", `/smtp/${id}/test`);
    router.push("/app/email-accounts");
  }); };
  return <form className="form" onSubmit={save} noValidate>
    <h2>Sender</h2>
    <Field label="Name for this account" help="Only you see this." error={wrong("label")}><input {...on("label")} /></Field>
    <div className="two"><Field label="From name" error={wrong("from_name")}><input {...on("from_name")} /></Field>
      <Field label="From email" error={wrong("from_email")}><input {...on("from_email")} type="email" autoComplete="off" /></Field></div>
    <h2>Outgoing server (SMTP)</h2>
    {me.data?.test_mail && <Note><span>This is a test copy of DakFlow. Its test mail server catches every email, so nothing reaches real people.</span>
      <Button onClick={() => setF({ ...f, host: "mailpit", port: "1025", security: "none", username: "", password: "" })}>Use the test mail server</Button></Note>}
    <Field label="Server" help="Your email provider lists this in its help pages." error={wrong("host")}><input {...on("host")} autoCapitalize="none" autoComplete="off" placeholder="smtp.example.com" /></Field>
    <div className="two">
      <Field label="Security" error={wrong("security")}><select value={f.security} onChange={(e) => setF({ ...f, security: e.target.value, port: e.target.value === "ssl" ? "465" : "587" })}>
        <option value="ssl">SSL (port 465)</option><option value="starttls">STARTTLS (port 587)</option>{f.security === "none" && <option value="none">None (local testing)</option>}</select></Field>
      <Field label="Port" error={wrong("port")}><input {...on("port")} inputMode="numeric" /></Field></div>
    <Field label="Username" error={wrong("username")}><input {...on("username")} autoCapitalize="none" autoComplete="off" /></Field>
    <Field label="Password" error={wrong("password")} help={`${kept} Gmail needs an app password, not your normal one.`}><input {...on("password")} type="password" autoComplete="new-password" /></Field>
    <Field label="Most emails per day" error={wrong("daily_limit")} help="Your provider’s own daily limit, or a little less. New addresses start lower, and DakFlow raises the number over time."><input {...on("daily_limit")} inputMode="numeric" /></Field>
    <h2>Bounce inbox</h2>
    <p className="help">Some emails are returned hours later. If you connect the inbox, DakFlow can see those messages and stop emailing bad addresses. Your daily limit only grows when this is connected. It opens only messages that look like bounces, and never changes or deletes anything.</p>
    <label className="check"><input type="checkbox" checked={inbox} onChange={(e) => { setInbox(e.target.checked); if (e.target.checked && !f.imap_username) setF({ ...f, imap_username: f.username }); }} /><span>Connect the inbox (recommended)</span></label>
    {inbox && <><div className="two"><Field label="Inbox server (IMAP)" error={wrong("imap_host")}><input {...on("imap_host")} autoCapitalize="none" autoComplete="off" placeholder="imap.example.com" /></Field>
      <Field label="Port" error={wrong("imap_port")}><input {...on("imap_port")} inputMode="numeric" /></Field></div>
      <Field label="Inbox username" error={wrong("imap_username")}><input {...on("imap_username")} autoCapitalize="none" autoComplete="off" /></Field>
      <Field label="Inbox password" error={wrong("imap_password")} help="Often the same as above."><input {...on("imap_password")} type="password" autoComplete="new-password" /></Field></>}
    <ErrorNote error={error} />
    <div><Button main type="submit" busy={busy}>Save and test</Button></div>
  </form>;
}
