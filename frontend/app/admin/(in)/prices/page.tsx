"use client";
import Link from "next/link";
import { useState } from "react";
import { Button, Confirm, Field, Head, Load, Note } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";

export default function PricesPage() {
  const from = useApi("/admin/prices");
  return <><Head title="Prices" sub="New prices show on the site at once, and count for the payments you record from now on." />
    <Load from={from}>{(d) => <Form start={d} />}</Load></>;
}

type Row = { key: string; name: string; price: string; emails: string };
const rows = (d: any): Row[] => d.plans.map((p: any) => ({ key: p.code, name: p.name, price: p.monthly_price, emails: String(p.monthly_emails) }));
const rest = (d: any) => ({ extra_price: d.extra.price, extra_emails: String(d.extra.emails), setup: d.smtp_setup_price, months: String(d.yearly_months_charged) });

function Form({ start }: { start: any }) {
  const [plans, setPlans] = useState(() => rows(start)), [f, setF] = useState(() => rest(start)), [own, setOwn] = useState(start.changed), [done, setDone] = useState(false), { busy, error, run } = useAction();
  const show = (d: any) => { setPlans(rows(d)); setF(rest(d)); setOwn(d.changed); setDone(true); };
  const plan = (key: string, k: "price" | "emails") => ({ value: plans.find((p) => p.key === key)![k], autoComplete: "off", inputMode: k === "price" ? "decimal" as const : "numeric" as const,
    onChange: (e: any) => { setDone(false); setPlans(plans.map((p) => p.key === key ? { ...p, [k]: e.target.value } : p)); } });
  const on = (k: keyof typeof f) => ({ value: f[k], autoComplete: "off", onChange: (e: any) => { setDone(false); setF({ ...f, [k]: e.target.value }); } });
  const wrong = (place: string) => error?.field === place ? error.message : undefined;
  const save = () => run(async () => show(await api("PUT", "/admin/prices", {
    plans: Object.fromEntries(plans.map((p) => [p.key, { monthly_price: p.price.trim(), monthly_emails: p.emails.trim() }])),
    extra: { price: f.extra_price.trim(), emails: f.extra_emails.trim() }, smtp_setup_price: f.setup.trim(), yearly_months_charged: f.months })));
  return <form className="form" noValidate onSubmit={(e) => { e.preventDefault(); save(); }}>
    {plans.map((p) => <section key={p.key} className="stack" aria-label={p.name}><h2>{p.name}</h2><div className="two">
      <Field label="Price a month ($)" error={wrong(`plans.${p.key}.monthly_price`)}><input {...plan(p.key, "price")} /></Field>
      <Field label="Emails a month" error={wrong(`plans.${p.key}.monthly_emails`)}><input {...plan(p.key, "emails")} /></Field></div></section>)}
    <section className="stack" aria-label="Yearly"><h2>Yearly</h2>
      <Field label="12 months cost as much as" error={wrong("yearly_months_charged")}><select {...on("months")}>{Array.from({ length: 12 }, (_, i) => <option key={i} value={i + 1}>{i === 11 ? "12 months, no discount" : i ? `${i + 1} months` : "1 month"}</option>)}</select></Field></section>
    <section className="stack" aria-label="Extra emails"><h2>Extra emails</h2><div className="two">
      <Field label="Price of a pack ($)" error={wrong("extra.price")}><input {...on("extra_price")} inputMode="decimal" /></Field>
      <Field label="Emails in a pack" error={wrong("extra.emails")}><input {...on("extra_emails")} inputMode="numeric" /></Field></div></section>
    <section className="stack" aria-label="Email account set-up"><h2>Email account set-up</h2>
      <Field label="Price, once ($)" error={wrong("smtp_setup_price")}><input {...on("setup")} inputMode="decimal" /></Field></section>
    <p className="small muted">Customers keep the plan they already paid for, with the same number of emails, until it ends.</p>
    {error && <Note kind="error"><span>{error.field ? "Not saved. Check the line marked above." : error.message}</span></Note>}
    {done && <Note kind="ok"><span>Saved. <Link href="/#pricing">See the prices on the site</Link></span></Note>}
    <div><Button main type="submit" busy={busy}>Save prices</Button></div>
    {own && <div><Confirm busy={busy} label="Use the first prices again" question="This removes the prices you saved here." yes="Use the first prices" onYes={() => run(async () => show(await api("DELETE", "/admin/prices")))} /></div>}
  </form>;
}
