"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Button, Field, Note } from "@/components/ui";
import { useApi } from "@/lib/api";
import { count, dateTime } from "@/lib/format";

/** The connected email accounts, with the only one already chosen. */
export function useAccounts(start = "") {
  const accounts = useApi<any[]>("/smtp"), [chosen, choose] = useState(start);
  const ready = accounts.data?.filter((a) => a.status === "ok") ?? [];
  useEffect(() => { if (!chosen && ready.length === 1) choose(ready[0].id); }, [accounts.data]);
  return { ready, chosen, choose, none: !!accounts.data && !ready.length };
}
export type Accounts = ReturnType<typeof useAccounts>;

/** Why a queued email has not gone out yet. The server sends `hold`. */
export function holdText({ why, until }: { why: string; until: string | null }) {
  return why === "limit" ? `Today’s limit is used. It goes out after ${dateTime(until)}.`
    : why === "server" ? `The email server did not answer. Next try after ${dateTime(until)}.`
    : why === "account" ? "It waits because the email account stopped working."
    : why === "bounces" ? "It waits because too many emails in its group bounced. We will check it with you."
    : "Sending is stopped for now. Contact us.";
}

/** `emails` is how many would go out now, to say before sending if some must wait. */
export function AccountField({ from: a, error, emails = 1 }: { from: Accounts; error?: string; emails?: number }) {
  if (a.none) return <Note kind="warn"><span>Connect your email account first. Emails go out from your own address.</span><Link className="btn" href="/app/email-accounts">Connect email</Link></Note>;
  const x = a.ready.find((r) => r.id === a.chosen);
  return <><Field label="Send from" help="Clivoy never switches to another account by itself." error={error}>
    <select value={a.chosen} onChange={(e) => a.choose(e.target.value)}>
      <option value="">Choose an email account</option>
      {a.ready.map((x) => <option key={x.id} value={x.id}>{x.label} ({x.from_email})</option>)}
    </select>
  </Field>
    {x?.hold && x.hold.why !== "limit" ? <Note kind="warn"><span>{holdText(x.hold)}</span></Note>
      : x && x.today_left < emails && <Note kind="warn"><span>{x.today_left ? `Only ${count(x.today_left)} of these ${count(emails)} emails can go out today.` : "Today’s limit for this address is used."} {x.today_left ? "The rest will go out from tomorrow." : emails === 1 ? "This email will go out tomorrow." : "These emails will go out from tomorrow."}</span></Note>}</>;
}

/** With `html`, the text pastes as a link in apps that can show one. */
export function Copy({ text, html, label = "Copy link" }: { text: string; html?: string; label?: string }) {
  const [copied, setCopied] = useState(""), plain = () => navigator.clipboard.writeText(text);
  const copy = () => html && typeof ClipboardItem !== "undefined" ? navigator.clipboard.write([new ClipboardItem({ "text/plain": new Blob([text], { type: "text/plain" }), "text/html": new Blob([html], { type: "text/html" }) })]).catch(plain) : plain();
  return <Button onClick={() => copy().then(() => setCopied(text), () => {})}>{copied === text ? "Copied" : label}</Button>;
}

/** Plain share links. Clivoy does not send WhatsApp or Telegram messages itself. */
export function Share({ url, text }: { url: string; text: string }) {
  return <div className="row">
    <a className="btn" href={`https://wa.me/?text=${encodeURIComponent(`${text}: ${url}`)}`} target="_blank" rel="noreferrer">WhatsApp</a>
    <a className="btn" href={`https://t.me/share/url?url=${encodeURIComponent(url)}&text=${encodeURIComponent(text)}`} target="_blank" rel="noreferrer">Telegram</a>
    <Copy text={url} />
  </div>;
}
