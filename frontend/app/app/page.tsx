"use client";
import Link from "next/link";
import { InvoiceTable } from "@/components/invoices";
import { Meter } from "@/components/usage";
import { Empty, Head, Load, Note } from "@/components/ui";
import { useApi } from "@/lib/api";
import { count, money } from "@/lib/format";

export default function Home() {
  const from = useApi("/dashboard", 30000);
  return <>
    <Head title="Home"><Link className="btn btn--main" href="/app/invoices/new">Create invoice</Link></Head>
    <Load from={from}>{(d) => {
      const steps = [
        [d.details_ready, "Add your address and a UPI ID or payment link", "/app/settings", "Open settings"],
        [d.smtp_ready, "Connect your email account and test it", d.smtp_count ? "/app/email-accounts" : "/app/email-accounts/new", d.smtp_count ? "Test account" : "Connect email"],
        [!!Object.keys(d.counts).length, "Create your first invoice", "/app/invoices/new", "Create invoice"],
      ] as const;
      return <>
        {d.smtp_problem && <Note kind="error"><span>The email account “{d.smtp_problem}” stopped working, so its emails are waiting.</span><Link href="/app/email-accounts">Fix it</Link></Note>}
        {d.paused_batches > 0 && <Note kind="warn"><span>A group of emails is paused because too many bounced. We will check it with you.</span><Link href="/app/emails">See emails</Link></Note>}
        {!!d.counts.unknown && <Note kind="warn"><span>{count(d.counts.unknown)} {d.counts.unknown === 1 ? "email has" : "emails have"} an unclear result. Check your sent mail and tell us what happened.</span><Link href="/app/emails?status=unknown">Check now</Link></Note>}
        {!!d.counts.failed && <Note kind="error"><span>{count(d.counts.failed)} {d.counts.failed === 1 ? "invoice was" : "invoices were"} not sent.</span><Link href="/app/invoices?status=failed">See why</Link></Note>}
        {steps.some(([done]) => !done) && <section className="stack stack--tight"><h2>Set up DakFlow</h2>
          <ol className="steps">{steps.map(([done, text, href, action]) => <li key={text}><span className={done ? "muted" : ""}>{text}</span>{done ? <span className="status status--good">Done</span> : <Link className="btn" href={href}>{action}</Link>}</li>)}</ol>
        </section>}
        <div className="split">
          <section className="stack">
            <div className="row row--between"><h2>Latest invoices</h2><Link href="/app/invoices">All invoices</Link></div>
            {d.recent.length ? <InvoiceTable rows={d.recent} /> : <Empty title="No invoices yet"><p className="muted">Invoices you create will show here.</p></Empty>}
          </section>
          <section className="stack">
            <h2>Waiting for payment</h2>
            <dl className="facts facts--big"><div><dt>{count(d.unpaid)} sent and unpaid</dt><dd>{money(d.unpaid_total)}</dd></div></dl>
            <h2>Emails this month</h2>
            <Meter usage={d.usage} />
            <p className="small muted">{count(d.sent_today)} of {count(d.daily_limit)} sent today.</p>
          </section>
        </div>
      </>;
    }}</Load>
  </>;
}
