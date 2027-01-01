import Link from "@/components/link";
import { Logo } from "@/components/logo";
import { phoneLink } from "@/lib/company";
import { currentCompany } from "@/lib/current-company";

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
