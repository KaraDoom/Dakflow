"use client";
import Link from "next/link";
import { useState } from "react";
import { BadRows, CsvSteps } from "@/components/csv";
import { AccountField, useAccounts } from "@/components/send";
import { Button, ErrorNote, Head, Note, Table } from "@/components/ui";
import { api, useAction, useKey } from "@/lib/api";
import { count, when } from "@/lib/format";

export default function Upload() {
  const { busy, error, run } = useAction(), accounts = useAccounts(), [key, renew] = useKey(), [booked, setBooked] = useState(0);
  if (booked) return <><Head title="Appointments booked" /><Note kind="ok"><span>{count(booked)} {booked === 1 ? "appointment is" : "appointments are"} in your calendar. The confirmations are queued and go out one by one, within your daily limit.</span><Link href="/app/appointments">See appointments</Link></Note></>;
  return <>
    <Head title="Upload appointments" sub="One row makes one appointment. Nothing is booked until you confirm." back={["/app/appointments", "Back to appointments"]} />
    <CsvSteps path="/appointments/csv" sample={<p className="help">Your file needs columns for the client’s name, email, service, date and time. In the service column, use the names of your meeting types.</p>}>{({ preview, good, bad, body, nav }) => <>
      <p><strong>{count(good.length)}</strong> of {count(preview.rows.length)} rows can be booked.</p>
      <BadRows rows={bad} />
      {good.length > 0 && <section className="stack"><h2>Ready to book</h2><Table caption="Rows that are ready" rows={good.map((r) => ({ ...r, id: r.row }))} columns={[
        { label: "Time", main: true, cell: (r: any) => <>{when(r.start, preview.timezone)}<span className="sub">{r.service}</span></> },
        { label: "Client", cell: (r: any) => <>{r.client_name}<span className="sub">{r.client_email}</span></> },
        { label: "Check", cell: (r: any) => r.warnings.join(" ") || <span className="muted">No problems</span> }]} /></section>}
      <div className="form"><AccountField from={accounts} emails={good.length} /><p className="small muted">Each appointment uses 1 email for the confirmation and 1 for each reminder of its meeting type.</p><ErrorNote error={error} /></div>
      <div className="row"><Button main busy={busy} disabled={!good.length || !accounts.chosen} onClick={() => run(async () => { const r = await api("POST", "/appointments/csv/create", { ...body, key, smtp_account_id: accounts.chosen }); renew(); setBooked(r.booked); })}>
        Book {count(good.length)}{bad.length > 0 && ` and skip ${count(bad.length)}`}</Button>{nav}</div>
    </>}</CsvSteps>
  </>;
}
