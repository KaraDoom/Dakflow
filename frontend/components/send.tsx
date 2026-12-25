"use client";
import Link from "@/components/link";
import { useEffect, useState } from "react";
import { Button, Field, Note } from "@/components/ui";
import { useApi } from "@/lib/api";

/** The connected email accounts, with the only one already chosen. */
export function useAccounts(start = "") {
  const accounts = useApi<any[]>("/smtp"), [chosen, choose] = useState(start);
  const ready = accounts.data?.filter((a) => a.status === "ok") ?? [];
  useEffect(() => { if (!chosen && ready.length === 1) choose(ready[0].id); }, [accounts.data]);
  return { ready, chosen, choose, none: !!accounts.data && !ready.length };
}
export type Accounts = ReturnType<typeof useAccounts>;

export function AccountField({ from: a, error }: { from: Accounts; error?: string }) {
  if (a.none) return <Note kind="warn"><span>Connect and test an email account before you send.</span><Link href="/app/email-accounts">Email accounts</Link></Note>;
  return <Field label="Send from" help="DakFlow never switches to another account by itself." error={error}>
    <select value={a.chosen} onChange={(e) => a.choose(e.target.value)}>
      <option value="">Choose an email account</option>
      {a.ready.map((x) => <option key={x.id} value={x.id}>{x.label} ({x.from_email})</option>)}
    </select>
  </Field>;
}

/** Plain share links. DakFlow does not send WhatsApp or Telegram messages itself. */
export function Share({ url, text }: { url: string; text: string }) {
  const [copied, setCopied] = useState(false);
  return <div className="row">
    <a className="btn" href={`https://wa.me/?text=${encodeURIComponent(`${text}: ${url}`)}`} target="_blank" rel="noreferrer">WhatsApp</a>
    <a className="btn" href={`https://t.me/share/url?url=${encodeURIComponent(url)}&text=${encodeURIComponent(text)}`} target="_blank" rel="noreferrer">Telegram</a>
    <Button onClick={async () => { await navigator.clipboard.writeText(url).then(() => setCopied(true), () => {}); }}>{copied ? "Copied" : "Copy link"}</Button>
  </div>;
}
