import Link from "@/components/link";
import { Logo } from "@/components/logo";

export default function SiteLayout({ children }: { children: React.ReactNode }) {
  return <>
    <header className="top"><div className="container top__in">
      <Link className="brand" href="/" aria-label="Clivoy, home"><Logo /></Link>
      <nav className="nav" aria-label="Main"><Link href="/#pricing">Pricing</Link><Link href="/login">Sign in</Link></nav>
    </div></header>
    {children}
    <footer className="foot"><div className="container foot__in">
      <p className="brand"><Logo /></p>
      <nav aria-label="More"><Link href="/apply">Apply</Link><Link href="/contact">Contact</Link><Link href="/terms">Terms</Link><Link href="/privacy">Privacy</Link><Link href="/refunds">Refunds</Link><Link href="/report">Report abuse</Link></nav>
    </div></footer>
  </>;
}
