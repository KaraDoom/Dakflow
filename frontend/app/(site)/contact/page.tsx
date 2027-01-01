import type { Metadata } from "next";
import Link from "next/link";
import { phoneLink } from "@/lib/company";
import { currentCompany } from "@/lib/current-company";

export const metadata: Metadata = { title: "Contact | Clivoy", description: "How to reach Clivoy with a question about an account, a payment or a page." };

export default async function Contact() {
  const c = await currentCompany();
  return <main className="container pub stack"><h1>Contact</h1>
    {(c.email || c.phone) && <p>Questions about an account, a payment or a page? {c.email && c.phone ? "Write or call." : c.email ? "Write to us." : "Call us."}</p>}
    {(c.email || c.phone || c.legal_name || c.address) && <dl className="facts">{c.email && <div><dt>Email</dt><dd><a href={`mailto:${c.email}`}>{c.email}</a></dd></div>}
      {c.phone && <div><dt>Phone</dt><dd><a href={phoneLink(c)}>{c.phone}</a></dd></div>}
      {c.legal_name && <div><dt>Business</dt><dd>{c.legal_name}</dd></div>}
      {c.address && <div><dt>Address</dt><dd className="sheet__addr">{c.address}</dd></div>}</dl>}
    <p>To open an account, <Link href="/apply">send an application</Link>. To tell us about a harmful page, <Link href="/report">report it</Link>.</p>
    <p>For questions about a proposal, invoice, appointment or invitation you received, contact the business that sent it.</p></main>;
}
