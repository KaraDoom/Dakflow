"use client";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import Link from "@/components/link";

const VIEWS = [["/app", "Business owner"], ["/admin", "DakFlow admin"], ["/", "Public site"], ["/b/sample", "Client booking a time"], ["/p/o2-1", "Client with a proposal"], ["/i/i46", "Client with an invoice"], ["/a/a4", "Client with an appointment"], ["/v/e1", "Invited guest"]];

/** Shown on every page of the sample version. */
export function DemoBar() {
  const menu = useRef<HTMLDetailsElement>(null), path = usePathname();
  const shut = () => menu.current?.removeAttribute("open");
  useEffect(shut, [path]);
  useEffect(() => {
    const away = (e: Event) => { if (!menu.current?.contains(e.target as Node)) shut(); }, key = (e: KeyboardEvent) => { if (e.key === "Escape") shut(); };
    addEventListener("pointerdown", away); addEventListener("keydown", key);
    return () => { removeEventListener("pointerdown", away); removeEventListener("keydown", key); };
  }, []);
  const reset = () => { for (const k of Object.keys(localStorage)) if (k.startsWith("dakflow-") && k !== "dakflow-nav") localStorage.removeItem(k); location.assign("/app"); };
  return <aside className="demo noprint" aria-label="Sample version">
    <p>Sample. No real emails are sent.</p>
    <details ref={menu}><summary>See it as</summary>
      <ul>{VIEWS.map(([href, text]) => <li key={href}><Link href={href} onClick={shut}>{text}</Link></li>)}<li><button type="button" onClick={reset}>Start again with new sample data</button></li></ul></details></aside>;
}
