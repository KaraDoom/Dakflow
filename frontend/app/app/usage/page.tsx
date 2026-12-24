"use client";
import { PaymentTable } from "@/components/payments";
import { Meter } from "@/components/usage";
import { Empty, Head, Load, Pager, Table, useQuery } from "@/components/ui";
import { useApi } from "@/lib/api";
import { count, date, dateTime } from "@/lib/format";

const KINDS: Record<string, string> = { grant: "Added", hold: "Held for sending", deduct: "Used", release: "Given back", expire: "Expired" };
const signed = (n: number) => n > 0 ? `+${count(n)}` : n < 0 ? `−${count(-n)}` : "0";

export default function Usage() {
  const q = useQuery(), from = useApi(`/usage?p=${q.page}`);
  return <><Head title="Plan and usage" /><Load from={from}>{(d) => <>
    <div className="split">
      <section className="stack"><h2>Emails this month</h2><Meter usage={d.usage} /></section>
      <dl className="facts"><div><dt>Plan</dt><dd>{d.usage.plan_name ?? "Not active"}</dd></div>
        {d.usage.plan_name && <><div><dt>Active until</dt><dd>{date(d.usage.plan_ends_at)}</dd></div>
          <div><dt>Plan emails left</dt><dd>{count(d.usage.plan_left)} of {count(d.usage.plan_granted)}</dd></div><div><dt>Extra emails left</dt><dd>{count(d.usage.extra_left)}</dd></div></>}</dl>
    </div>
    <section className="section"><h2>History</h2>
      {d.history.length ? <><Table caption="Email history" rows={d.history} columns={[
        { label: "What", main: true, cell: (r: any) => <>{KINDS[r.kind]}{(r.invoice || r.note) && <span className="sub">{r.invoice ? `Invoice ${r.invoice}` : r.note}</span>}</> },
        { label: "When", cell: (r: any) => dateTime(r.at) }, { label: "Balance change", right: true, cell: (r: any) => <span className="fig">{signed(r.available)}</span> }]} /><Pager more={d.more} /></>
        : <Empty title="Nothing yet" />}</section>
    <section className="section"><h2>Payments</h2>
      <PaymentTable rows={d.payments} /></section>
  </>}</Load></>;
}
