"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import { NEW_PAYMENT, PaymentFields, paymentBody } from "@/components/payment";
import { PaymentTable } from "@/components/payments";
import { Meter } from "@/components/usage";
import { Button, Confirm, Empty, ErrorNote, Field, Head, Load, Note, Status, Table } from "@/components/ui";
import { api, useAction, useApi, useKey } from "@/lib/api";
import { count, date } from "@/lib/format";

export default function Customer() {
  const { id } = useParams<{ id: string }>(), from = useApi(`/admin/customers/${id}`);
  return <Load from={from}>{(d) => <Details d={d} reload={from.reload} />}</Load>;
}

function Details({ d, reload }: { d: any; reload: () => Promise<void> }) {
  const [limit, setLimit] = useState(String(d.fixed_limit ?? "")), [pay, setPay] = useState<any>(null), [key, renew] = useKey(), [done, setDone] = useState("");
  const act = useAction(), paying = useAction();
  const change = (body: any, message: string) => act.run(async () => { await api("PUT", `/admin/customers/${d.id}`, body); setDone(message); await reload(); });
  return <>
    <Head title={d.name} sub={d.login_email} back={["/admin/customers", "Back to customers"]}><Status of={d.status} /></Head>
    <ErrorNote error={act.error} />{done && <Note kind="ok"><span>{done}</span></Note>}
    <div className="split">
      <div className="stack">
        <dl className="facts">{[["Contact", d.contact_name], ["Phone", d.phone], ["Address", d.address], ["Customer since", date(d.created_at)], ["Plan", d.usage.plan_name ? `${d.usage.plan_name}, until ${date(d.usage.plan_ends_at)}` : "Not active"],
          ["Next plan", d.upcoming.map((x: any) => `${x.plan} from ${date(x.starts_at)}`).join(", ")]].filter(([, v]) => v).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
        <h2>Payments</h2>
        {pay ? <form className="form" noValidate onSubmit={(e) => { e.preventDefault(); paying.run(async () => {
          await api("POST", `/admin/customers/${d.id}/payments`, { ...paymentBody(pay), key }); renew(); setPay(null); setDone("Payment recorded."); await reload(); }); }}>
          <PaymentFields value={pay} onChange={setPay} error={paying.error} /><ErrorNote error={paying.error} />
          <div className="row"><Button main type="submit" busy={paying.busy}>Record payment</Button><Button onClick={() => setPay(null)}>Go back</Button></div></form>
          : <div><Button onClick={() => { setDone(""); setPay({ ...NEW_PAYMENT }); }}>Record a payment</Button></div>}
        <PaymentTable rows={d.payments} />
        <h2>Email accounts</h2>
        {d.accounts.length ? <Table caption="Email accounts" rows={d.accounts} columns={[
          { label: "Address", main: true, cell: (r: any) => <>{r.from_email}<span className="sub">{r.host}</span></> }, { label: "State", cell: (r: any) => <Status of={r.status} /> },
          { label: "SPF", cell: (r: any) => <Status of={r.spf} /> }, { label: "DKIM", cell: (r: any) => <Status of={r.dkim} /> }, { label: "DMARC", cell: (r: any) => <Status of={r.dmarc} /> },
          { label: "A day", right: true, cell: (r: any) => <span className="fig">{count(r.today_limit)}</span> }]} />
          : <Empty title="None connected yet" />}
      </div>
      <div className="stack">
        <h2>Usage</h2><Meter usage={d.usage} />
        <h2>Daily sending limit</h2>
        <form className="stack" onSubmit={(e) => { e.preventDefault(); change({ daily_limit: limit === "" ? null : Number(limit) }, "Daily limit saved."); }}>
          <Field label="Emails a day" help={`Leave empty for automatic: the limit grows while few emails bounce. Now ${count(d.daily_limit)} a day, ${count(d.sent_today)} sent today.${d.needed_per_day > d.daily_limit ? ` This plan needs about ${d.needed_per_day} a day to use every email.` : ""}`}><input inputMode="numeric" placeholder="Automatic" value={limit} onChange={(e) => setLimit(e.target.value)} /></Field>
          <div><Button type="submit" busy={act.busy} disabled={!/^\d*$/.test(limit) || limit === String(d.fixed_limit ?? "")}>Save limit</Button></div></form>
        <h2>Account</h2>
        {!d.signed_up && <p className="small muted">They have not set a password yet.</p>}
        <div className="row"><Button busy={act.busy} onClick={() => act.run(async () => { await api("POST", `/admin/customers/${d.id}/password-link`); setDone(`A new password link was emailed to ${d.login_email}.`); })}>Email a password link</Button>
          {d.status === "active" ? <Confirm danger busy={act.busy} label="Suspend account" question="Sending stops at once." yes="Suspend" onYes={() => change({ status: "suspended" }, "The account is suspended.")} />
            : <Button busy={act.busy} onClick={() => change({ status: "active" }, "The account is active again.")}>Make active again</Button>}</div>
      </div>
    </div></>;
}
