"use client";
import { useEffect, useState } from "react";
import { Button, ErrorNote, Field, Head, Load, Note } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { setZone } from "@/lib/format";
import { ZoneField } from "@/components/zone";
import { STATE_LIST, STATES } from "@/lib/tax";

export default function Settings() {
  const from = useApi("/settings");
  return <><Head title="Settings" sub="These details appear on your invoices. Invoices you already sent do not change." /><Load from={from}>{(d) => <Form start={d} reload={from.reload} />}</Load></>;
}

function Form({ start, reload }: { start: any; reload: () => void }) {
  const [f, setF] = useState(start), [saved, setSaved] = useState(false), [stamp, setStamp] = useState(0);
  const save = useAction(), logo = useAction();
  useEffect(() => setSaved(false), [f]);
  const on = (k: string) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const rupees = f.currency === "INR", gst = rupees && f.default_tax === "gst";
  const setGstin = (v: string) => { const code = v.trim().slice(0, 2); setF({ ...f, gstin: v, state_code: STATES[code] ? code : f.state_code }); };
  const wrong = (k: string) => save.error?.field === k ? save.error.message : undefined;
  const upload = (file?: File) => file && logo.run(async () => { const form = new FormData(); form.append("file", file); await api("POST", "/settings/logo", form); setStamp(Date.now()); reload(); });
  return <>
    <form className="form" noValidate onSubmit={(e) => { e.preventDefault(); save.run(async () => { const { has_logo, gst_rates, currencies, tax_year, timezones, coming_appointments, ...body } = f; await api("PUT", "/settings", { ...body, next_invoice_number: Number(f.next_invoice_number), next_tax_invoice_number: Number(f.next_tax_invoice_number) }); setZone(f.timezone); setSaved(true); reload(); }); }}>
      <h2>Business details</h2>
      <Field label="Business name" error={wrong("name")}><input {...on("name")} autoComplete="organization" /></Field>
      <div className="two"><Field label="Email shown on invoices" error={wrong("email")}><input {...on("email")} type="email" autoComplete="email" /></Field>
        <Field label="Phone" optional error={wrong("phone")}><input {...on("phone")} type="tel" autoComplete="tel" /></Field></div>
      <Field label="Address"><textarea {...on("address")} rows={3} autoComplete="street-address" /></Field>
      <ZoneField names={f.timezones} value={f.timezone} error={wrong("timezone")} onChange={(timezone) => setF({ ...f, timezone })} help="Your appointments, invitations, proposals and emails use it, and clients see its name." />
      {f.timezone !== start.timezone && <Note kind="warn"><span>{start.coming_appointments > 0 && `${start.coming_appointments} coming ${start.coming_appointments === 1 ? "appointment" : "appointments"} will show a different clock time. The real time stays the same. `}Your working hours keep the same clock times, now in the new zone. Invitations you already made and proposals you already sent do not change.</span></Note>}
      <h2>Currency and tax</h2>
      <Field label="Currency" error={wrong("currency")} help="New invoices use it. A draft changes when you save it again.">
        <select value={f.currency} onChange={(e) => setF({ ...f, currency: e.target.value, default_tax: e.target.value === "INR" ? f.default_tax : "tax" })}>{f.currencies.map((c: any) => <option key={c.code} value={c.code}>{c.name} ({c.code})</option>)}</select></Field>
      {rupees && <><Field label="Tax you usually charge" help="You can change this on each invoice. An invoice without a tax rate has no tax.">
          <select value={f.default_tax} onChange={(e) => setF({ ...f, default_tax: e.target.value })}><option value="tax">Tax, with any name and rate</option><option value="gst">GST in India (CGST, SGST or IGST)</option></select></Field>
        <div className="two"><Field label="GSTIN" optional={!gst} error={wrong("gstin")} help="Needed only to charge GST."><input name="gstin" value={f.gstin} onChange={(e) => setGstin(e.target.value)} autoCapitalize="characters" autoComplete="off" /></Field>
          <Field label="State" optional={!gst} error={wrong("state_code")}><select value={f.state_code} onChange={(e) => setF({ ...f, state_code: e.target.value })}><option value="">Choose a state</option>{STATE_LIST.map(([code, name]) => <option key={code} value={code}>{name}</option>)}</select></Field></div></>}
      {!gst && <div className="two"><Field label="Name of your tax" error={wrong("tax_name")} help="For example Tax, VAT or Sales tax."><input {...on("tax_name")} autoComplete="off" /></Field>
        <Field label="Your tax number" optional error={wrong("tax_number")} help="Shown on invoices with tax."><input {...on("tax_number")} autoComplete="off" /></Field></div>}
      <label className="check"><input type="checkbox" checked={f.email_shows_tax} onChange={(e) => setF({ ...f, email_shows_tax: e.target.checked })} /><span>Show the tax breakup in the email too</span></label>
      <h2>How clients pay you</h2>
      {rupees && <Field label="UPI ID" optional error={wrong("upi_id")} help="Example: name@bank. Your clients get a UPI button and a QR code."><input {...on("upi_id")} autoCapitalize="none" autoComplete="off" /></Field>}
      <Field label="Payment link" optional error={wrong("payment_link")} help="A link from your bank or payment company. It must start with https://"><input {...on("payment_link")} type="url" autoComplete="off" /></Field>
      <h2>Invoice numbers</h2>
      <div className="two"><Field label="Starts with" optional error={wrong("invoice_prefix")}><input {...on("invoice_prefix")} autoComplete="off" /></Field>
        <Field label="Next number" error={wrong("next_invoice_number")} help={`Next invoice: ${f.invoice_prefix}${String(f.next_invoice_number).padStart(4, "0")}`}><input {...on("next_invoice_number")} inputMode="numeric" /></Field></div>
      {rupees && f.gstin && <div className="two"><Field label="GST invoices start with" optional error={wrong("tax_invoice_prefix")} help="Up to 4 characters."><input {...on("tax_invoice_prefix")} maxLength={4} autoComplete="off" /></Field>
        <Field label="Next GST invoice number" error={wrong("next_tax_invoice_number")} help={`Next GST invoice: ${f.tax_invoice_prefix}${f.tax_year}/${String(f.next_tax_invoice_number).padStart(4, "0")}. It starts again at 1 every April.`}><input {...on("next_tax_invoice_number")} inputMode="numeric" /></Field></div>}
      <ErrorNote error={save.error} />{saved && <Note kind="ok"><span>Saved.</span></Note>}
      <div><Button main type="submit" busy={save.busy}>Save settings</Button></div>
    </form>
    <section className="section"><h2>Logo</h2>
      {start.has_logo && <img className="sheet__logo" src={`/api/settings/logo?${stamp}`} alt="Your logo" />}
      <div className="form"><Field label={start.has_logo ? "Replace logo" : "Add logo"} help="PNG, JPG or WebP, smaller than 2 MB."><input type="file" accept="image/png,image/jpeg,image/webp" disabled={logo.busy} onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} /></Field>
        <ErrorNote error={logo.error} />
        {start.has_logo && <div><Button busy={logo.busy} onClick={() => logo.run(async () => { await api("DELETE", "/settings/logo"); reload(); })}>Remove logo</Button></div>}</div></section>
  </>;
}
