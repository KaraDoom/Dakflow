"use client";
import { ChevronsLeft, LogOut, Menu, X, type LucideIcon } from "lucide-react";
import Link from "@/components/link";
import { Logo } from "@/components/logo";
import { usePathname } from "next/navigation";
import { ReactNode, Suspense, useEffect, useRef, useState } from "react";

export type NavLink = { href: string; text: string; icon: LucideIcon; also?: string[] };

/** The signed-in frame: a sidebar that shrinks to icons on a computer, and a drawer on a phone. */
export function Shell({ links, more = [], home, name, onOut, children }: { links: NavLink[]; more?: NavLink[]; home: string; name: string; onOut: () => void; children: ReactNode }) {
  const path = usePathname(), [open, setOpen] = useState(false), [small, setSmall] = useState(false);
  const button = useRef<HTMLButtonElement>(null), close = useRef<HTMLButtonElement>(null);
  useEffect(() => setSmall(document.documentElement.dataset.nav === "closed"), []);
  useEffect(() => setOpen(false), [path]);
  useEffect(() => {
    if (!open) return;
    close.current?.focus();
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") hide(); };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, [open]);
  const hide = () => { setOpen(false); button.current?.focus(); };
  const shrink = () => {
    const next = !small;
    setSmall(next);
    if (next) document.documentElement.dataset.nav = "closed"; else delete document.documentElement.dataset.nav;
    try { localStorage.setItem("clivoy-nav", next ? "closed" : "open"); } catch { /* private window: lasts until a reload */ }
  };
  const here = (l: NavLink) => l.href === home ? path === home : [l.href, ...(l.also ?? [])].some((h) => path === h || path.startsWith(`${h}/`));
  const item = (l: NavLink) => <li key={l.href}><Link href={l.href} title={small ? l.text : undefined} aria-current={here(l) ? "page" : undefined} onClick={() => setOpen(false)}><l.icon /><span>{l.text}</span></Link></li>;
  return <div className="shell">
    <header className="bar noprint">
      <button ref={button} type="button" className="icon" aria-label="Open menu" aria-expanded={open} aria-controls="nav" onClick={() => setOpen(true)}><Menu /></button>
      <Link className="brand" href={home}><Logo name={name} /></Link>
    </header>
    {open && <div className="shade" onClick={hide} />}
    <aside id="nav" className="side noprint" data-open={open}>
      <div className="side__top">
        <Link className="brand" href={home} aria-label={`${name}, home`}><Logo name={name} /></Link>
        <button type="button" className="icon side__shrink" aria-label={small ? "Open sidebar" : "Close sidebar"} title={small ? "Open sidebar" : "Close sidebar"} aria-expanded={!small} aria-controls="nav" onClick={shrink}><ChevronsLeft /></button>
        <button ref={close} type="button" className="icon side__close" aria-label="Close menu" onClick={hide}><X /></button>
      </div>
      <nav aria-label="Main"><ul>{links.map(item)}</ul>
        <ul className="side__end">{more.map(item)}<li><button type="button" title={small ? "Sign out" : undefined} onClick={onOut}><LogOut /><span>Sign out</span></button></li></ul></nav>
    </aside>
    <main className="container main" inert={open}><Suspense>{children}</Suspense></main>
  </div>;
}

/** Links between the pages of one section. */
export function Tabs({ label, links }: { label: string; links: [string, string][] }) {
  const path = usePathname();
  return <nav className="tabs" aria-label={label}>{links.map(([href, text]) => <Link key={href} href={href} aria-current={path === href ? "page" : undefined}>{text}</Link>)}</nav>;
}
