"use client";
import { useState } from "react";
import Link from "@/components/link";
import { Button, ErrorNote, Field, Head } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { count, price } from "@/lib/format";

const START = { business_name: "", contact_name: "", email: "", phone: "", city: "", website: "", about: "", email_provider: "", plan_code: "", gst: "", company: "" };

export default function Apply() {
  const { data: site } = useApi("/public/site"), { busy, error, run } = useAction();
  const [f, setF] = useState(START), [done, setDone] = useState(false), [miss, setMiss] = useState(false);
  const on = (k: keyof typeof START) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const wrong = (k: string) => error?.field === k ? error.message : undefined;
  if (done) return <main className="container pub stack"><Head title="We have your application" /><p>We will call or email you to talk about your business and the payment. Then we create your account.</p></main>;
  return <main className="container pub stack">
    <Head title="Apply for an account" sub="We check every business before we open an account." />
    <form className="form" noValidate onSubmit={(e) => { e.preventDefault(); setMiss(!f.gst); if (!f.gst) return; run(async () => { const { gst, ...rest } = f; await api("POST", "/public/applications", { ...rest, gst_registered: gst === "yes" }); setDone(true); window.scrollTo(0, 0); }); }}>
      <Field label="Business name" error={wrong("business_name")}><input {...on("business_name")} autoComplete="organization" /></Field>
      <Field label="Your name" error={wrong("contact_name")}><input {...on("contact_name")} autoComplete="name" /></Field>
      <div className="two"><Field label="Email" error={wrong("email")}><input {...on("email")} type="email" autoComplete="email" /></Field>
        <Field label="Phone" error={wrong("phone")}><input {...on("phone")} type="tel" autoComplete="tel" /></Field></div>
      <div className="two"><Field label="City" optional><input {...on("city")} autoComplete="address-level2" /></Field><Field label="Website" optional><input {...on("website")} autoComplete="url" /></Field></div>
      <Field label="What does your business do?" error={wrong("about")}><textarea {...on("about")} /></Field>
      <fieldset className="field"><legend>Is your business registered for tax, such as GST or VAT?</legend>
        <label className="check"><input type="radio" name="gst" checked={f.gst === "no"} onChange={() => setF({ ...f, gst: "no" })} /><span>No</span></label>
        <label className="check"><input type="radio" name="gst" checked={f.gst === "yes"} onChange={() => setF({ ...f, gst: "yes" })} /><span>Yes</span></label>
        {miss && !f.gst && <p className="help help--error" role="alert">Choose yes or no.</p>}</fieldset>
      <Field label="Who provides your email?" optional help="For example Gmail, Zoho or your web host. Microsoft 365 may not work, because Microsoft is ending password sign-in for sending."><input {...on("email_provider")} /></Field>
      <Field label="Plan you want" optional><select {...on("plan_code")}><option value="">Not sure yet</option>{site?.plans.plans.map((p: any) => <option key={p.code} value={p.code}>{p.name}, {count(p.monthly_emails)} emails, {price(p.monthly_price)} a month</option>)}</select></Field>
      <div className="trap" aria-hidden="true"><label>Company<input {...on("company")} tabIndex={-1} autoComplete="off" /></label></div>
      <p className="small">By sending this, you agree to our <Link href="/terms">terms of use</Link>. Our <Link href="/privacy">privacy policy</Link> says how we use your details.</p>
      <ErrorNote error={error} /><div><Button main type="submit" busy={busy}>Send application</Button></div>
    </form></main>;
}
