"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Addresses, people } from "@/components/addresses";
import { MailingCard } from "@/components/mailing";
import { AccountField, useAccounts } from "@/components/send";
import { Button, ErrorNote, Field, Head } from "@/components/ui";
import { api, useAction, useApi, useKey } from "@/lib/api";
import { count } from "@/lib/format";

export default function WriteToMany() {
  const router = useRouter(), me = useApi("/settings"), usage = useApi("/usage"), accounts = useAccounts(), { busy, error, run, clear } = useAction(), [key] = useKey();
  const [f, setF] = useState({ subject: "", message: "" }), [emails, setEmails] = useState(""), n = people(emails), left = usage.data?.usage.left;
  const on = (k: keyof typeof f) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const wrong = (k: string) => error?.field === k ? error.message : undefined;
  return <><Head title="Write to many people" sub="Everyone gets the same email, one by one." back={["/app/bulk", "Back to bulk sending"]} />
    <div className="pair">
      <form className="form" noValidate onChange={() => error && clear()} onSubmit={(e) => { e.preventDefault(); run(async () => {
        const r = await api("POST", "/mailings", { ...f, emails, key, smtp_account_id: accounts.chosen }); router.push(`/app/bulk/${r.id}`); }); }}>
        <Field label="Subject" error={wrong("subject")}><input {...on("subject")} maxLength={150} autoComplete="off" /></Field>
        <Field label="Message" help="Plain text. Links that you write out can be opened in most mail apps." error={wrong("message")}><textarea {...on("message")} rows={8} maxLength={5000} /></Field>
        <Addresses label="Email addresses" value={emails} onChange={setEmails} error={wrong("emails")} />
        <AccountField from={accounts} emails={n || 1} />
        <p className="small muted">Write only to people who expect to hear from you, not to bought lists. Every email has a link to stop more of them.</p>
        {!["subject", "message", "emails"].includes(error?.field ?? "") && <ErrorNote error={error} />}
        <div className="row"><Button main type="submit" busy={busy} disabled={!accounts.chosen || !n}>{n > 1 ? `Send to ${count(n)} people` : "Send"}</Button>
          <span className="small muted">{n > 0 && `Uses ${count(n)} ${n === 1 ? "email" : "emails"}. `}{left !== undefined && `You have ${count(left)} left.`}</span></div>
      </form>
      <div className="stack"><p className="small muted">They get this</p><MailingCard m={{ ...f, business: me.data?.name, contact: me.data?.email, address: me.data?.address }} /></div>
    </div></>;
}
