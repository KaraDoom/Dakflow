import Link from "@/components/link";
import { Mark } from "@/components/logo";

/** The frame around pages that a customer's clients and guests see. */
export function PublicFrame({ page, wide, children }: { page: string; wide?: boolean; children: React.ReactNode }) {
  return <><main className="container pub" style={{ maxWidth: wide ? 1040 : 820 }}>{children}</main>
    <footer className="foot noprint"><div className="container foot__in" style={{ maxWidth: wide ? 1040 : 820 }}><p className="small muted">Made with <Link className="made" href="/"><Mark size={16} />Clivoy</Link></p>
      <p className="small"><Link href="/privacy">Privacy</Link> · <Link href={`/report?page=${encodeURIComponent(page)}`}>Report abuse</Link></p></div></footer></>;
}
export function Gone({ what }: { what: string }) {
  return <main className="narrow"><h1>This {what} is not available</h1><p>The link may be wrong, or the page may have been removed. Contact the person who sent it to you.</p></main>;
}
export const publicUrl = (path: string) => `${(process.env.PUBLIC_URL || "http://localhost:3000").replace(/\/$/, "")}${path}`;
