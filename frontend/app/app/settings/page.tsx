"use client";
import { useEffect, useState } from "react";
import { Button, ErrorNote, Field, Head, Load, Note } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { DEMO, fileUrl } from "@/lib/files";

export default function Settings() {
  const from = useApi("/settings");
  return <><Head title="Settings" sub="These details appear on your invoices. Invoices you already sent do not change." /><Load from={from}>{(d) => <Form start={d} reload={from.reload} />}</Load></>;
}

function Form({ start, reload }: { start: any; reload: () => void }) {
  const [f, setF] = useState(start), [saved, setSaved] = useState(false), [stamp, setStamp] = useState(0);
  const save = useAction(), logo = useAction();
  useEffect(() => setSaved(false), [f]);
  const on = (k: string) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const wrong = (k: string) => save.error?.field === k ? save.error.message : undefined;
  const upload = (file?: File) => file && logo.run(async () => { const form = new FormData(); form.append("file", file); await api("POST", "/settings/logo", form); setStamp(Date.now()); reload(); });
  return <>
    <form className="form" noValidate onSubmit={(e) => { e.preventDefault(); save.run(async () => { const { has_logo, ...body } = f; await api("PUT", "/settings", { ...body, next_invoice_number: Number(f.next_invoice_number) }); setSaved(true); }); }}>
      <h2>Business details</h2>
      <Field label="Business name" error={wrong("name")}><input {...on("name")} autoComplete="organization" /></Field>
      <div className="two"><Field label="Email shown on invoices" error={wrong("email")}><input {...on("email")} type="email" autoComplete="email" /></Field>
        <Field label="Phone" optional error={wrong("phone")}><input {...on("phone")} type="tel" autoComplete="tel" /></Field></div>
      <Field label="Address"><textarea {...on("address")} rows={3} autoComplete="street-address" /></Field>
      <h2>How clients pay you</h2>
      <Field label="UPI ID" optional error={wrong("upi_id")} help="Example: name@bank. Your clients get a UPI button and a QR code."><input {...on("upi_id")} autoCapitalize="none" autoComplete="off" /></Field>
      <Field label="Payment link" optional error={wrong("payment_link")} help="A link from your bank or payment company. It must start with https://"><input {...on("payment_link")} type="url" autoComplete="off" /></Field>
      <h2>Invoice numbers</h2>
      <div className="two"><Field label="Starts with" optional error={wrong("invoice_prefix")}><input {...on("invoice_prefix")} autoComplete="off" /></Field>
        <Field label="Next number" error={wrong("next_invoice_number")} help={`Next invoice: ${f.invoice_prefix}${String(f.next_invoice_number).padStart(4, "0")}`}><input {...on("next_invoice_number")} inputMode="numeric" /></Field></div>
      <ErrorNote error={save.error} />{saved && <Note kind="ok"><span>Saved.</span></Note>}
      <div><Button main type="submit" busy={save.busy}>Save settings</Button></div>
    </form>
    <section className="section"><h2>Logo</h2>
      {start.has_logo && <img className="sheet__logo" src={DEMO ? fileUrl("/settings/logo") : `/api/settings/logo?${stamp}`} alt="Your logo" />}
      <div className="form"><Field label={start.has_logo ? "Replace logo" : "Add logo"} help="PNG, JPG or WebP, smaller than 2 MB."><input type="file" accept="image/png,image/jpeg,image/webp" disabled={logo.busy} onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} /></Field>
        <ErrorNote error={logo.error} />
        {start.has_logo && <div><Button busy={logo.busy} onClick={() => logo.run(async () => { await api("DELETE", "/settings/logo"); reload(); })}>Remove logo</Button></div>}</div></section>
  </>;
}
