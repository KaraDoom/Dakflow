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
    {!d.check_inbox_ready && <Note kind="warn"><span><strong>The check inbox is not set up.</strong> Every new address stays at 10 emails a day until you add it, or until you set a number on the customer’s page.</span><Link className="btn" href="/admin/set-up">Set it up</Link></Note>}
    {!d.booking_ready && <Note kind="warn"><span><strong>Online booking is closed for every customer.</strong> It opens when you save two free Cloudflare keys.</span><Link className="btn" href="/admin/set-up">Set it up</Link></Note>}
    {d.mail_problem && <Note kind="error"><span className="wrap"><strong>Clivoy’s own emails are failing, so password links do not arrive.</strong> {d.mail_problem}</span><Link className="btn" href="/admin/set-up">Fix it</Link></Note>}
    <ul className="steps">{([
      [d.new_applications, "Applications to answer", "/admin/applications?status=new"], [d.open_reports, "Abuse reports to check", "/admin/abuse"],
      [d.paused_batches, "Email groups paused for bounces", "/admin/sending"], [d.failed_accounts, "Email accounts not working", "/admin/sending"],
      [d.paused_announcements, "Emails to all customers waiting for you", "/admin/email"],
      [d.failed_checks, "Sender checks without a result", "/admin/customers"],
      [d.unknown, "Emails with an unclear result", "/admin/sending"]] as [number, string, string][]).map(([n, text, href]) =>
        <li key={text}><span className={n ? "" : "muted"}>{text}: <strong>{count(n)}</strong></span>{n > 0 && <Link className="btn" href={href}>Open</Link>}</li>)}</ul>
    <dl className="facts facts--big"><div><dt>Active customers</dt><dd>{count(d.customers)}</dd></div><div><dt>Emails accepted today</dt><dd>{count(d.accepted_today)}</dd></div><div><dt>Emails waiting</dt><dd>{count(d.waiting)}</dd></div></dl>
  </>}</Load></>;
}
