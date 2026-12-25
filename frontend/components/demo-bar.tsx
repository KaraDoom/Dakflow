"use client";
import Link from "@/components/link";

const VIEWS = [["/app/invoices", "Invoices"], ["/app/appointments", "Appointments"], ["/app/invitations", "Invitations"], ["/admin", "Admin"], ["/", "Public site"], ["/b/sample", "Booking page"], ["/i/i46", "Client’s invoice"], ["/a/a4", "Client’s appointment"], ["/v/e1", "Guest’s invitation"]];

/** Shown on every page of the sample version. */
export function DemoBar() {
  const reset = () => { for (const k of Object.keys(localStorage)) if (k.startsWith("dakflow-")) localStorage.removeItem(k); location.assign("/app"); };
  return <aside className="demo noprint" aria-label="Sample version"><div className="container demo__in">
    <p><strong>Sample version.</strong> No real emails are sent. Your changes stay in this browser.</p>
    <nav aria-label="Sample screens">{VIEWS.map(([href, text]) => <Link key={href} href={href}>{text}</Link>)}<button type="button" className="link" onClick={reset}>Start again</button></nav></div></aside>;
}
