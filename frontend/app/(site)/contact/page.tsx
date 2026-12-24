import type { Metadata } from "next";
import { fromApi } from "@/lib/server";

export const metadata: Metadata = { title: "Contact | DakFlow", description: "How to reach DakFlow." };

export default async function Contact() {
  const s = await fromApi("/public/site");
  return <main className="container pub stack"><h1>Contact</h1>
    <p>Questions about an account, a payment or a page? Write or call.</p>
    <dl className="facts">{s.support_email && <div><dt>Email</dt><dd><a href={`mailto:${s.support_email}`}>{s.support_email}</a></dd></div>}
      {s.support_phone && <div><dt>Phone</dt><dd><a href={`tel:${s.support_phone.replace(/\s/g, "")}`}>{s.support_phone}</a></dd></div>}
      {s.legal_name && <div><dt>Business</dt><dd>{s.legal_name}</dd><dd className="sheet__addr">{s.legal_address}</dd></div>}</dl>
    <p>For questions about an invoice, appointment or invitation you received, contact the business that sent it.</p></main>;
}
