"use client";
import Link from "next/link";
import { useState } from "react";
import { Button, ErrorNote, Field, Head, Load, Note, useQuery } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";

export default function WriteEmail() {
  const q = useQuery(), from = useApi("/admin/services"), { busy, error, run } = useAction();
  const [f, setF] = useState({ to: q.get("to"), subject: "", message: "" }), [sent, setSent] = useState("");
  const on = (k: keyof typeof f) => ({ value: f[k], onChange: (e: any) => { setSent(""); setF({ ...f, [k]: e.target.value }); } });
  const wrong = (k: string) => error?.field === k ? error.message : undefined;
  return <><Head title="Write email" sub="Send one email to a customer or an applicant." />
    <Load from={from}>{(d) => { const mail = d.groups.email; return !mail.ready ? <Note kind="warn"><span>Set up Clivoy’s own email first.</span><Link className="btn" href="/admin/set-up">Open set-up</Link></Note>
      : <form className="form" noValidate onSubmit={(e) => { e.preventDefault(); run(async () => { await api("POST", "/admin/email", f); setSent(f.to); setF({ to: f.to, subject: "", message: "" }); }); }}>
        <dl className="facts"><div><dt>Send from</dt><dd>{mail.values.system_from_email}</dd><dd className="sub"><Link href="/admin/set-up">Change</Link></dd></div></dl>
        <Field label="To" error={wrong("to")}><input {...on("to")} type="email" autoComplete="off" /></Field>
        <Field label="Subject" error={wrong("subject")}><input {...on("subject")} maxLength={200} autoComplete="off" /></Field>
        <Field label="Message" error={wrong("message")}><textarea {...on("message")} rows={9} maxLength={5000} /></Field>
        {error && !error.field && <ErrorNote error={error} />}{sent && <Note kind="ok"><span>The mail server accepted your email to {sent}.</span></Note>}
        <div><Button main type="submit" busy={busy} disabled={!f.to.trim() || !f.subject.trim() || !f.message.trim()}>Send email</Button></div>
        <p className="small muted">To send an invoice or proposal for a customer from their own address, open their account from the customer’s page.</p></form>; }}</Load></>;
}
