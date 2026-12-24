import Link from "next/link";

const VIEWS = [["/", "Public site"], ["/app", "Customer app"], ["/admin", "Admin"], ["/b/sample", "Booking page"], ["/v/e1", "Invitation"], ["/i/i46", "Client’s invoice"], ["/a/a4", "Client’s appointment"]];

/** Shown on every page of the sample version. */
export function DemoBar() {
  return <aside className="demo noprint" aria-label="Sample version"><div className="container demo__in">
    <p><strong>Sample version.</strong> All data is made up. Nothing is sent or saved.</p>
    <nav aria-label="Sample screens">{VIEWS.map(([href, text]) => <Link key={href} href={href}>{text}</Link>)}</nav></div></aside>;
}
