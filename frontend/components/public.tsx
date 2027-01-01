import Link from "next/link";
import { Mark } from "@/components/logo";

/** The frame around pages that a customer's clients and guests see. `inside` is for a page that another website shows, where links must open outside. */
export function PublicFrame({ page, wide, inside, children }: { page: string; wide?: boolean; inside?: boolean; children: React.ReactNode }) {
  const out = inside ? { target: "_blank", rel: "noreferrer" } : {}, width = { maxWidth: wide ? 1040 : 820 };
  return <><main className={`container pub${inside ? " pub--inside" : ""}`} style={width}>{children}</main>
    <footer className="foot noprint"><div className="container foot__in" style={width}><p className="small muted">Made with <Link className="made" href="/" {...out}><Mark size={16} />Clivoy</Link></p>
      <p className="small"><Link href="/privacy" {...out}>Privacy</Link> · <Link href={`/report?page=${encodeURIComponent(page)}`} {...out}>Report abuse</Link></p></div></footer></>;
}
export function Gone({ what }: { what: string }) {
  return <main className="narrow"><h1>This {what} is not available</h1><p>The link may be wrong, or the page may have been removed. Contact the person who sent it to you.</p></main>;
}
export const publicUrl = (path: string) => `${(process.env.PUBLIC_URL || "http://localhost:3000").replace(/\/$/, "")}${path}`;
