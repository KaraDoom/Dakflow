"use client";
import Link from "next/link";
import { useState } from "react";
import { count, price } from "@/lib/format";

export function Prices({ plans: p }: { plans: any }) {
  const [yearly, setYearly] = useState(false);
  const year = (v: string) => { const n = BigInt(v.replace(".", "")) * BigInt(p.yearly_months_charged); return `${n / 100n}.${String(n % 100n).padStart(2, "0")}`; };
  return <>
    <div className="row row--between"><h2>Prices</h2>
      <fieldset className="seg"><legend className="visually-hidden">Pay for</legend>
        <input type="radio" name="pay" id="pay-m" checked={!yearly} onChange={() => setYearly(false)} /><label htmlFor="pay-m">Monthly</label>
        <input type="radio" name="pay" id="pay-y" checked={yearly} onChange={() => setYearly(true)} /><label htmlFor="pay-y">Yearly</label></fieldset></div>
    <div className="prices"><table className="table table--stack"><caption className="visually-hidden">Plans</caption>
      <thead><tr><th scope="col">Plan</th><th scope="col">Emails</th><th scope="col" className="r">Price</th></tr></thead>
      <tbody>{p.plans.map((x: any) => <tr key={x.code}><td className="main-cell"><h3>{x.name}</h3></td><td data-label="Emails">{count(x.monthly_emails)} a month</td>
        <td data-label="Price" className="r"><span><span className="big">{price(yearly ? year(x.monthly_price) : x.monthly_price)}</span> {yearly ? "a year" : "a month"}</span></td></tr>)}</tbody></table></div>
    <div className="stack" style={{ marginTop: "var(--space-lg)" }}>
      <p>{yearly ? p.yearly_months_charged === 12 ? "Yearly is one payment for 12 months. Your emails still arrive month by month." : `Yearly gives you 12 months for the price of ${p.yearly_months_charged}. Your emails still arrive month by month.` : "Unused plan emails expire at the end of each month."}</p>
      <p>Need more? {count(p.extra.emails)} extra emails cost {price(p.extra.price)}, and stay valid while your plan is active. We can also set up your email account for {price(p.smtp_setup_price)}, once.</p>
      <p>One email means one message accepted by your email provider.</p>
      <p>Prices are in US dollars. Your own invoices can use your currency, with or without tax, such as VAT, sales tax or Indian GST. Government e-invoicing in India (IRN) is not included yet.</p>
      <div><Link className="btn btn--big" href="/apply">Apply for an account</Link></div></div>
  </>;
}
