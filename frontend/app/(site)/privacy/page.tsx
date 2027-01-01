import type { Metadata } from "next";
import { Updated, WriteToUs } from "@/components/company";
import { owner as ownerOf } from "@/lib/company";
import { currentCompany } from "@/lib/current-company";

export const metadata: Metadata = { title: "Privacy policy | Clivoy", description: "What Clivoy stores, why, and your choices." };

export default async function Privacy() {
  const c = await currentCompany(), owner = ownerOf(c);
  return <main className="container pub prose"><h1>Privacy policy</h1><Updated on={c.policies_updated} />
    <p>Clivoy helps businesses send proposals, invoices, appointments and invitations from their own email accounts.{owner && ` It is run by ${owner}${c.address && `, ${c.address.replace(/\s*\n\s*/g, ", ")}`}.`} This policy says what we store, why, and what you can ask us to do.</p>
    <h2>If you apply or have an account</h2><p>We store:</p>
    <ul><li>what you type in the application and in your settings, such as your name, business, email, phone, address and tax number</li>
      <li>your payments to us: amount, date, method and reference</li>
      <li>your email server settings, and a record of what was sent and what was done in your account</li>
      <li>the proposals, invoices, appointments, invitations and client details that you add</li></ul>
    <p>We use this to check your business, run your account, send the emails you ask for, and prevent abuse. If you have an account, we write to you about it and about changes to the service. We may also send you news and offers, and each of those has a link to stop them. Your email passwords are stored encrypted, and we never show them. We do not store your Clivoy password itself, only a code that lets us check it.</p>
    <p>Clivoy’s administrator can open your account to set it up, help you or check for abuse. Each opening, and the changes our activity log records, are kept in that log. We use what we see there only for those reasons.</p>
    <h2>If a business used Clivoy to contact you</h2><p>We store what that business entered about you, such as your name, email address, phone, address and tax number, and the document, appointment or invitation it sent you. We also store the answer of your email server. The business decides what to enter and why. We handle it for that business.</p>
    <h2>If you answer or book online</h2><p>We store what you type when you book an appointment, answer an invitation, or accept or decline a proposal, and the business that sent you the link can see it. If you report a page, we store your report and your email address if you give one. Only we see reports.</p>
    <h2>Connected inboxes</h2><p>A business can connect its inbox so that Clivoy can find returned emails. Clivoy reads the sender and type of new messages, opens only those that look like returned emails, and never changes or deletes anything in the inbox.</p>
    <h2>Connected calendars and video accounts</h2><p>A business can connect Google Calendar, Outlook or Zoom. Clivoy then:</p>
    <ul><li>reads when the calendar is busy, to hide those times from clients. It does not read what the events are about</li>
      <li>adds, changes and removes only the events and video meetings of appointments made with Clivoy</li>
      <li>stores the address of the connected account, its busy times, and the keys for access, which are encrypted</li></ul>
    <p>We use this only to run the booking calendar. We do not sell it, use it for advertising or to train AI, and nobody here reads it, unless the business asks for help, or it is needed for security or by law. The business can disconnect at any time, and we then delete the keys and busy times. Clivoy’s use of information received from Google APIs follows the <a href="https://developers.google.com/terms/api-services-user-data-policy" target="_blank" rel="noreferrer">Google API Services User Data Policy</a>, including the Limited Use requirements.</p>
    <h2>Technical details and cookies</h2><p>We use your IP address to limit repeated tries and stop misuse. We use one cookie to keep you signed in, and your browser remembers whether your menu is open. We do not use advertising or tracking cookies.</p>
    <h2>Who else receives your details</h2><p>We do not sell your details or use them for advertising. They are shared only with:</p>
    <ul><li>the business that you are dealing with, and its email provider and yours, which carry the emails</li>
      <li>the companies that host Clivoy and carry our own messages, such as password links</li>
      <li>Google, Microsoft or Zoom, if the business connected its account there. They get the time of an appointment and, in its calendar, the client’s name, email address, phone and place</li>
      <li>Cloudflare, on booking pages that use its Turnstile check. It receives technical details, such as your IP address, to check that you are a person</li>
      <li>authorities, when the law requires it</li></ul>
    <p>These companies may keep or handle details in other countries.</p>
    <h2>How long we keep details</h2><p>We keep an account’s records while the account is open. After that, we keep them until you ask us to delete them. We may have to keep some records longer, such as payments, because the law requires it. If you stop emails from a business, we keep your address on its stop list, while it uses Clivoy, so that it is not emailed again.</p>
    <h2>Your choices</h2><p>You can ask to see, correct or delete your details, or complain about how we use them. Please <WriteToUs email={c.email} />. If a business used Clivoy to contact you, you can also ask that business.{c.deletion_days && ` When you ask us to delete your details, we do it within ${c.deletion_days} days, except for records that the law requires us to keep and the stop list above.`} Every email that a business sends you through Clivoy has a link to stop more of them. Depending on where you live, you can also complain to your data protection authority.</p>
    <h2>Changes</h2><p>If we change this policy, we put the new version here with a new date.</p></main>;
}
