"use client";
import Link from "next/link";
import { InvoiceTable } from "@/components/invoices";
import { holdText } from "@/components/send";
import { Meter } from "@/components/usage";
import { Empty, Head, Load } from "@/components/ui";
import { useApi } from "@/lib/api";
import { count, money, when } from "@/lib/format";

export default function Home() {
  const from = useApi("/dashboard", 30000), me = useApi("/me"), has = (f: string) => !!me.data && !me.data.features_off.includes(f), invoices = has("invoices");
  return <>
    <Head title="Home">{invoices && <Link className="btn btn--main" href="/app/invoices/new">Create invoice</Link>}</Head>
    <Load from={from}>{(d) => {
      const steps = [
        [d.smtp_ready, "Connect your email account and test it, so you can send", d.smtp_count ? "/app/email-accounts" : "/app/email-accounts/new", d.smtp_count ? "Test account" : "Connect email"],
        [d.details_ready, "Add your address and how clients can pay you", "/app/settings", "Open settings"],
        ...(has("appointments") ? [[d.has_services, "Add a meeting type and your working hours, to take appointments", "/app/appointments/settings", "Booking settings"] as const] : []),
        ...(invoices ? [[!!Object.keys(d.counts).length, "Create your first invoice", "/app/invoices/new", "Create invoice"] as const] : []),
      ] as const;
      const go = (href: string, text: string) => <Link className="btn" href={href}>{text}</Link>, one = (n: number, single: string, many: string) => n === 1 ? `1 ${single}` : `${count(n)} ${many}`;
      const alerts: { key: string; text: React.ReactNode; sub?: string; action: React.ReactNode }[] = [
        ...d.missed_reminders.map((m: any) => ({ key: m.id, text: <><Link href={`/app/appointments/${m.id}`}>{m.client}</Link> did not get the reminder email</>, sub: `${when(m.starts_at, d.timezone)}. ${m.why}`,
          action: m.phone ? <a className="btn" href={`tel:${m.phone.replace(/[^+\d]/g, "")}`}>Call client</a> : go(`/app/appointments/${m.id}`, "Open") })),
        ...(d.smtp_problem ? [{ key: "smtp", text: `The email account “${d.smtp_problem}” stopped working, so its emails are waiting`, action: go("/app/email-accounts", "Fix it") }] : []),
        ...d.held.map((h: any, n: number) => ({ key: `held${n}`, text: one(h.count, "email is waiting", "emails are waiting"), sub: holdText(h).replace("It goes", h.count === 1 ? "It goes" : "They go"), action: go("/app/emails?status=queued", "See emails") })),
        ...(d.paused_batches ? [{ key: "paused", text: "A group of emails is paused because too many bounced. We will check it with you", action: go("/app/emails", "See emails") }] : []),
        ...(d.time_requests ? [{ key: "times", text: one(d.time_requests, "client waits for your answer about an appointment", "clients wait for your answer about appointments"), action: go("/app/appointments?view=requests", "Answer") }] : []),
        ...(d.unclear ? [{ key: "unclear", text: one(d.unclear, "email may not have been sent", "emails may not have been sent"), action: go("/app/emails?status=unknown", "Check") }] : []),
        ...(d.counts.failed ? [{ key: "failed", text: one(d.counts.failed, "invoice was not sent", "invoices were not sent"), action: go("/app/invoices?status=failed", "See why") }] : []),
      ];
      return <>
        {alerts.length > 0 && <section className="alert" aria-labelledby="todo"><h2 id="todo">Needs your attention</h2>
          <ul className="steps">{alerts.map((x) => <li key={x.key}><span>{x.text}{x.sub && <span className="sub wrap">{x.sub}</span>}</span>{x.action}</li>)}</ul></section>}
        {steps.some(([done]) => !done) && <section className="stack stack--tight"><h2>Set up Clivoy</h2>
          <ol className="steps">{steps.map(([done, text, href, action]) => <li key={text}><span className={done ? "muted" : ""}>{text}</span>{done ? <span className="status status--good">Done</span> : <Link className="btn" href={href}>{action}</Link>}</li>)}</ol>
        </section>}
        <dl className="facts facts--big">
          <div><dt>Waiting for payment</dt><dd>{d.unpaid_totals.map((x: any) => money(x.total, x.currency)).join(" + ") || money("0")}</dd><dd className="sub">{count(d.unpaid)} {d.unpaid === 1 ? "invoice" : "invoices"}</dd></div>
          <div><dt>Emails left</dt><dd>{d.usage.plan_name ? count(d.usage.left) : "No plan"}</dd><dd className="sub">{count(d.sent_today)} of {count(d.daily_limit)} sent today</dd></div>
        </dl>
        {(!d.usage.plan_name || d.usage.warn || d.usage.left === 0) && <Meter usage={d.usage} />}
        <div className="split">
          <section className="stack">
            <div className="row row--between"><h2>Latest invoices</h2><Link href="/app/invoices">All invoices</Link></div>
            {d.recent.length ? <InvoiceTable rows={d.recent.slice(0, 5)} short /> : <Empty title="No invoices yet"><p className="muted">Invoices you create will show here.</p></Empty>}
          </section>
          {d.coming.length > 0 && <section className="stack">
            <div className="row row--between"><h2>Next appointments</h2><Link href="/app/appointments">All</Link></div>
            <ul className="steps">{d.coming.slice(0, 4).map((a: any) => <li key={a.id}><span><Link href={`/app/appointments/${a.id}`}>{when(a.starts_at, d.timezone)}</Link><span className="sub">{a.client_name}, {a.service}</span></span></li>)}</ul>
          </section>}
        </div>
      </>;
    }}</Load>
  </>;
}
