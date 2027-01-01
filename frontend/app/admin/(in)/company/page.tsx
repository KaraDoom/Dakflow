"use client";
import { useEffect, useState } from "react";
import Link from "@/components/link";
import { Button, Confirm, ErrorNote, Field, Head, Load, Note } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { type Company, fileCompany } from "@/lib/company";

export default function CompanyPage() {
  const from = useApi("/admin/company");
  return <><Head title="Company details" sub="These details are public. They show on the contact page, in the footer and in the policies." />
    <Load from={from}>{(d) => <Form saved={d.details} />}</Load></>;
}

function Form({ saved }: { saved: Partial<Company> }) {
  const [f, setF] = useState<Company>({ ...fileCompany, ...saved }), [done, setDone] = useState(false), [own, setOwn] = useState(Object.keys(saved).length > 0), { busy, error, run } = useAction();
  useEffect(() => setDone(false), [f]);
  const on = (k: keyof Company) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const wrong = (k: keyof Company) => error?.field === k ? error.message : undefined;
  // Only what differs from company.json is saved, so a later change in the file still counts for the rest.
  const changed = Object.fromEntries(Object.entries(f).filter(([k, v]) => v.trim() !== fileCompany[k as keyof Company]));
  return <form className="form" noValidate onSubmit={(e) => { e.preventDefault(); run(async () => { await api("PUT", "/admin/company", changed); setOwn(Object.keys(changed).length > 0); setDone(true); }); }}>
    <h2>How people reach you</h2>
    <Field label="Business name" error={wrong("legal_name")} help="The registered name, or your own name if the business is not registered."><input {...on("legal_name")} autoComplete="organization" /></Field>
    <div className="two"><Field label="Email" error={wrong("email")}><input {...on("email")} type="email" autoComplete="email" /></Field>
      <Field label="Phone" optional error={wrong("phone")} help="With the country code."><input {...on("phone")} type="tel" autoComplete="tel" /></Field></div>
    <Field label="Address" optional error={wrong("address")}><textarea {...on("address")} rows={3} autoComplete="street-address" /></Field>
    <h2>Policies</h2>
    <div className="two"><Field label="Days to ask for a refund" optional error={wrong("refund_days")} help="Counted from the payment."><input {...on("refund_days")} inputMode="numeric" autoComplete="off" /></Field>
      <Field label="Days to delete someone’s details" optional error={wrong("deletion_days")} help="Counted from when they ask you."><input {...on("deletion_days")} inputMode="numeric" autoComplete="off" /></Field></div>
    <div className="two"><Field label="Country or state whose law applies" optional error={wrong("law")}><input {...on("law")} autoComplete="off" /></Field>
      <Field label="City of the courts" optional error={wrong("courts")} help="Shown only together with the law."><input {...on("courts")} autoComplete="off" /></Field></div>
    <Field label="Policies last changed on" error={wrong("policies_updated")} help="Change this when you change something in this part."><input {...on("policies_updated")} type="date" /></Field>
    <p className="small muted">An empty line is left out of the pages.</p>
    <ErrorNote error={error} />{done && <Note kind="ok"><span>Saved. See the <Link href="/contact">contact page</Link>, <Link href="/privacy">privacy policy</Link>, <Link href="/terms">terms</Link> and <Link href="/refunds">refunds</Link>.</span></Note>}
    <div><Button main type="submit" busy={busy}>Save details</Button></div>
    {own && <div><Confirm busy={busy} label="Use the file again" question="This removes the changes you saved here." yes="Use the file" onYes={() => run(async () => { await api("PUT", "/admin/company", {}); setOwn(false); setF(fileCompany); })} /></div>}
  </form>;
}
