import Link from "@/components/link";
import { InvoiceSheet } from "@/components/sheet";
import { Prices } from "@/components/prices";
import { fromApi } from "@/lib/server";
import "./home.css";

const SAMPLE = { number: "INV-0042", issue_date: "2027-01-04", due_date: "2027-01-18", notes: "", total: "18500.00",
  business: { name: "Example Studio", address: "Pune", email: "hello@example.com", phone: "" }, client: { name: "Example Client", address: "" },
  items: [{ description: "Shop photography, one day", quantity: "1", unit_price: "15000.00", amount: "15000.00" }, { description: "Edited pictures", quantity: "14", unit_price: "250.00", amount: "3500.00" }] };

const DOES = [
  ["Proposals", "Write one or upload a PDF. The client accepts online, and the draft invoice is ready for you."],
  ["Invoices", "Fill in a form, or upload a CSV to make many at once. Each client gets a clean PDF and a page with your UPI code."],
  ["Appointments", "Share a booking link with your free times. Clients get a calendar invite and a reminder the day before."],
  ["Invitations", "Send one link with your picture, date and place. Guests reply yes, no or maybe, and you see the list."],
];
const START = [["Apply", "Tell us about your business. It takes a few minutes."], ["We call you", "We answer your questions and confirm the plan."],
  ["Pay directly", "By UPI or bank transfer. No card is needed."], ["Connect your email", "Do it yourself, or ask us to set it up."]];

export default async function Home() {
  const site = await fromApi("/public/site");
  return <main>
    <section className="desk"><div className="container hero">
      <div className="hero__text"><h1>Send invoices from your own email</h1>
        <p>Proposals, invoices, appointments and invitations, sent from the address your clients know.</p>
        <div className="row"><Link className="btn btn--main btn--big" href="/apply">Apply for an account</Link><a className="btn btn--big" href="#pricing">See prices</a></div></div>
      <div className="scene"><InvoiceSheet inv={SAMPLE} />
        <div className="envelope" aria-hidden="true"><p><strong>Example Studio</strong><br />hello@example.com</p><p>To: Example Client<br />Invoice INV-0042</p></div></div>
    </div></section>
    <section className="band"><div className="container trio"><h2>Four jobs, one place</h2>
      <ul className="does">{DOES.map(([t, p]) => <li key={t}><h3>{t}</h3><p>{p}</p></li>)}</ul></div></section>
    <section className="band band--rule"><div className="container trio"><h2>You see what really happened</h2>
      <div className="stack"><p>DakFlow shows the real answer from your email provider for every message. If an address bounces, it stops emailing it. If a result is unclear, it asks you and never sends twice.</p>
        <p>Your email password is stored encrypted and never shown again.</p></div></div></section>
    <section className="band band--rule"><div className="container"><h2>How to start</h2>
      <ol className="start">{START.map(([t, p]) => <li key={t}><h3>{t}</h3><p className="muted">{p}</p></li>)}</ol></div></section>
    <section className="band band--rule" id="pricing"><div className="container"><Prices plans={site.plans} /></div></section>
  </main>;
}
