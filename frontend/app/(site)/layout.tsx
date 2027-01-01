import type { Metadata } from "next";
import Link from "next/link";
import { Logo } from "@/components/logo";
import { phoneLink } from "@/lib/company";
import { currentCompany } from "@/lib/current-company";
import { ABOUT, siteUrl } from "@/lib/seo";

/* For search engines and link previews. Each page takes its own title and description into these. The pages that clients
 * open, such as an invoice, are outside this folder, so their previews never advertise Clivoy. */
export function generateMetadata(): Metadata {
  return { metadataBase: new URL(siteUrl()), description: ABOUT, alternates: { canonical: "./" }, openGraph: { type: "website", siteName: "Clivoy", url: "./" }, twitter: { card: "summary_large_image" } };
}

export default async function SiteLayout({ children }: { children: React.ReactNode }) {
  const company = await currentCompany();
  return <>
    <header className="top"><div className="container top__in">
      <Link className="brand" href="/" aria-label="Clivoy, home"><Logo /></Link>
      <nav className="nav" aria-label="Main"><Link href="/#pricing">Pricing</Link><Link href="/login">Sign in</Link></nav>
    </div></header>
    {children}
    <footer className="foot"><div className="container foot__in">
      <div><p className="brand"><Logo /></p>
        {(company.email || company.phone) && <p className="small foot__reach">{company.email && <a href={`mailto:${company.email}`}>{company.email}</a>}{company.phone && <a href={phoneLink(company)}>{company.phone}</a>}</p>}</div>
      <nav aria-label="More"><Link href="/apply">Apply</Link><Link href="/contact">Contact</Link><Link href="/terms">Terms</Link><Link href="/privacy">Privacy</Link><Link href="/refunds">Refunds</Link><Link href="/report">Report abuse</Link></nav>
    </div></footer>
  </>;
}
