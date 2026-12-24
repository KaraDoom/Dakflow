import type { Metadata } from "next";
import { fromApi } from "@/lib/server";

export const metadata: Metadata = { title: "Privacy | DakFlow", description: "What DakFlow stores and why." };

export default async function Privacy() {
  const s = await fromApi("/public/site");
  return <main className="container pub prose"><h1>Privacy</h1>
    <p>{s.legal_name || "The operator of DakFlow"} runs this service. This page says what we store and why.</p>
    <h2>If you apply or have an account</h2><p>We store your business and contact details, payment records, email settings and activity. We use them to run your account. Your email passwords are encrypted, and we never show them.</p>
    <h2>If a business emailed you</h2><p>We store your name, email address and the invoice, appointment or invitation on behalf of that business. We also store what its email provider answered. We do not use your details for anything else, and we do not sell them.</p>
    <h2>If you book an appointment or answer an invitation</h2><p>We store what you type and show it to that business only. Booking pages may use Cloudflare Turnstile to check that you are a person, so Cloudflare receives technical details such as your IP address.</p>
    <h2>Bounce messages</h2><p>If a business connects its inbox, DakFlow checks who sent new messages and opens only those that look like returned emails.</p>
    <h2>Cookies</h2><p>We use one cookie to keep you signed in. We do not use advertising or tracking cookies.</p>
    <h2>Your choices</h2><p>Every email has a link to stop emails from that business. To see, correct or delete your details, contact the business that emailed you{s.support_email && <>, or write to <a href={`mailto:${s.support_email}`}>{s.support_email}</a></>}.</p></main>;
}
