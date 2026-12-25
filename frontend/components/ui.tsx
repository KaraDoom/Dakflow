"use client";
import Link from "@/components/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { cloneElement, ReactElement, ReactNode, Suspense, useEffect, useId, useState } from "react";
import type { ApiError } from "@/lib/api";

export function Button({ busy, main, danger, children, ...rest }: { busy?: boolean; main?: boolean; danger?: boolean } & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type="button" {...rest} disabled={busy || rest.disabled} aria-busy={busy || undefined}
    className={`btn${main ? " btn--main" : ""}${danger ? " btn--danger" : ""}`}>{busy ? "Working…" : children}</button>;
}

/** Asks once more, in place, before something that cannot be undone. */
export function Confirm({ label, question, yes, onYes, busy, danger }: { label: string; question: string; yes: string; onYes: () => void; busy?: boolean; danger?: boolean }) {
  const [asking, ask] = useState(false);
  if (!asking) return <Button danger={danger} busy={busy} onClick={() => ask(true)}>{label}</Button>;
  return <span className="row" role="group" aria-label={question}>
    <span className="small">{question}</span>
    <Button danger={danger} autoFocus onClick={() => { ask(false); onYes(); }}>{yes}</Button>
    <Button onClick={() => ask(false)}>Go back</Button>
  </span>;
}

export function Field({ label, help, error, optional, children }: { label: string; help?: ReactNode; error?: string | null; optional?: boolean; children: ReactElement<any> }) {
  const id = useId();
  const note = error || help;
  return <div className="field">
    <label htmlFor={id}>{label}{optional && <span className="opt"> (optional)</span>}</label>
    {cloneElement(children, { id, className: "input", "aria-invalid": error ? true : undefined, "aria-describedby": note ? `${id}-h` : undefined })}
    {note && <p id={`${id}-h`} className={`help${error ? " help--error" : ""}`}>{note}</p>}
  </div>;
}

export function Note({ kind, children }: { kind?: "error" | "warn" | "ok"; children: ReactNode }) {
  return <div className={`note${kind ? ` note--${kind}` : ""}`} role={kind === "error" ? "alert" : "status"}>{children}</div>;
}
export const ErrorNote = ({ error }: { error: ApiError | null }) => error ? <Note kind="error"><span>{error.message}</span></Note> : null;

const WORDS: Record<string, [string, string]> = {
  draft: ["Draft", ""], queued: ["Queued", ""], sending: ["Sending", ""], sent: ["Sent", "good"], failed: ["Failed", "bad"],
  unknown: ["Unclear", "warn"], accepted: ["Accepted by server", "good"], bounced: ["Bounced", "bad"],
  paid: ["Paid", "good"], unpaid: ["Unpaid", ""], active: ["Active", "good"], suspended: ["Suspended", "bad"],
  ok: ["Working", "good"], untested: ["Not tested", "warn"], off: ["Not connected", ""],
  pass: ["Found", "good"], missing: ["Missing", "warn"], invalid: ["Not valid", "bad"], unchecked: ["Not checked", ""], waiting: ["Checking", ""],
  warn: ["Warning", "warn"], new: ["New", "warn"], contacted: ["Contacted", ""], approved: ["Approved", "good"], rejected: ["Rejected", ""],
  cancelled: ["Cancelled", ""], booked: ["Booked", "good"], confirmed: ["Confirmed by client", "good"], request: ["New time asked", "warn"],
  yes: ["Yes", "good"], no: ["No", ""], maybe: ["Maybe", "warn"],
  open: ["Open", "warn"], closed: ["Closed", ""],
};
export function Status({ of, word }: { of: string; word?: string }) {
  const [text, tone] = WORDS[of] ?? [of, ""];
  return <span className={`status${tone ? ` status--${tone}` : ""}`}>{word ?? text}</span>;
}

/** Loading, error, or the content. */
export function Load<T>({ from, children }: { from: { data?: T; error?: string; reload: () => void }; children: (data: T) => ReactNode }) {
  if (from.data) return <>{from.error && <Note kind="error"><span>{from.error}</span></Note>}{children(from.data)}</>;
  if (from.error) return <Note kind="error"><span>{from.error}</span><Button onClick={from.reload}>Try again</Button></Note>;
  return <div className="stack" role="status" aria-label="Loading">{["72%", "100%", "88%", "94%", "60%"].map((w) => <div key={w} className="bone" style={{ width: w }} />)}</div>;
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="empty"><h2>{title}</h2>{children}</div>;
}

export function Head({ title, sub, back, children }: { title: string; sub?: ReactNode; back?: [string, string]; children?: ReactNode }) {
  useEffect(() => { document.title = `${title} | DakFlow`; }, [title]);
  return <div className="stack stack--tight">
    {back && <p className="small"><Link href={back[0]}>{back[1]}</Link></p>}
    <div className="head"><div className="stack stack--tight"><h1>{title}</h1>{sub && <p>{sub}</p>}</div>{children && <div className="row">{children}</div>}</div>
  </div>;
}

/** Filters and page numbers live in the address, so Back and refresh work. */
export function useQuery() {
  const params = useSearchParams(), router = useRouter(), path = usePathname();
  const set = (changes: Record<string, string>) => {
    const next = new URLSearchParams(params);
    if (!("p" in changes)) next.delete("p");
    for (const [k, v] of Object.entries(changes)) v ? next.set(k, v) : next.delete(k);
    router.replace(`${path}${next.size ? `?${next}` : ""}`, { scroll: false });
  };
  return { get: (k: string) => params.get(k) ?? "", set, page: Math.max(1, Number(params.get("p")) || 1), string: params.toString() };
}

export function Pager({ more }: { more: boolean }) {
  const { page, set } = useQuery();
  if (page === 1 && !more) return null;
  return <nav className="pager" aria-label="Pages">
    <Button disabled={page === 1} onClick={() => set({ p: page > 2 ? String(page - 1) : "" })}>Newer</Button>
    <span className="small muted">Page {page}</span>
    <Button disabled={!more} onClick={() => set({ p: String(page + 1) })}>Older</Button>
  </nav>;
}

export type Column<T> = { label: string; right?: boolean; main?: boolean; cell: (row: T) => ReactNode };
export function Table<T extends { id?: string | number }>({ caption, rows, columns }: { caption: string; rows: T[]; columns: Column<T>[] }) {
  return <table className="table table--stack">
    <caption className="visually-hidden">{caption}</caption>
    <thead><tr>{columns.map((c, i) => <th key={i} scope="col" className={c.right ? "r" : undefined}>{c.label || <span className="visually-hidden">Actions</span>}</th>)}</tr></thead>
    <tbody>{rows.map((row, n) => <tr key={row.id ?? n}>{columns.map((c, i) =>
      <td key={i} data-label={c.label} className={[c.right && "r", c.main && "main-cell"].filter(Boolean).join(" ") || undefined}>{c.cell(row)}</td>)}</tr>)}</tbody>
  </table>;
}

export function Shell({ links, home, name, onOut, children }: { links: [string, string][]; home: string; name: string; onOut: () => void; children: ReactNode }) {
  const path = usePathname(), [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [path]);
  const here = (href: string) => href === home ? path === home : path.startsWith(href);
  return <>
    <header className="top"><div className="container top__in">
      <Link className="brand" href={home} aria-label={`${name}, home`}>{name}</Link>
      <button type="button" className="btn menu" aria-expanded={open} aria-controls="nav" onClick={() => setOpen(!open)}>Menu</button>
      <nav id="nav" className="nav" aria-label="Main" data-open={open}>
        {links.map(([href, text]) => <Link key={href} href={href} aria-current={here(href) ? "page" : undefined}>{text}</Link>)}
        <button type="button" className="nav__out" onClick={onOut}>Sign out</button>
      </nav>
    </div></header>
    <main className="container main"><Suspense>{children}</Suspense></main>
  </>;
}
