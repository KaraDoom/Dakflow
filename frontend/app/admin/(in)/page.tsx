"use client";
import Link from "next/link";
import { Confirm, ErrorNote, Head, Load, Note } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { count } from "@/lib/format";

export default function AdminHome() {
  const from = useApi("/admin/dashboard", 15000), { busy, error, run } = useAction();
  const flip = (on: boolean) => run(async () => { await api("POST", "/admin/stop-all", { on }); await from.reload(); });
  return <><Head title="Admin home" /><ErrorNote error={error} /><Load from={from}>{(d) => <>
    <Note kind={d.stop_all ? "error" : undefined}>
      <span>{d.stop_all ? <strong>All sending is stopped. Queued emails wait until you allow it again.</strong> : "Sending is on for all customers."}</span>
      {d.stop_all ? <Confirm busy={busy} label="Allow sending again" question="Queued emails will start to go out." yes="Allow sending" onYes={() => flip(false)} />
        : <Confirm danger busy={busy} label="Stop all sending" question="Stop every customer’s emails?" yes="Stop all" onYes={() => flip(true)} />}</Note>
    <ul className="steps">{([
      [d.new_applications, "new applications", "/admin/applications?status=new"], [d.open_reports, "open abuse reports", "/admin/abuse"],
      [d.paused_batches, "groups of emails paused for bounces", "/admin/sending"], [d.failed_accounts, "email accounts not working", "/admin/sending"],
      [d.unknown, "emails with an unclear result", "/admin/sending"]] as [number, string, string][]).map(([n, text, href]) =>
        <li key={text}><span className={n ? "" : "muted"}><strong className="fig">{count(n)}</strong> {text}</span>{n > 0 && <Link className="btn" href={href}>Open</Link>}</li>)}</ul>
    <dl className="facts facts--big"><div><dt>Active customers</dt><dd>{count(d.customers)}</dd></div><div><dt>Emails accepted today</dt><dd>{count(d.accepted_today)}</dd></div><div><dt>Emails waiting</dt><dd>{count(d.waiting)}</dd></div></dl>
  </>}</Load></>;
}
