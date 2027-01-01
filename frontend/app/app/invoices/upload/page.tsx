"use client";
import Link from "next/link";
import { useState } from "react";
import { BadRows, CsvSteps } from "@/components/csv";
import { SendPanel } from "@/components/invoices";
import { Button, ErrorNote, Head, Note, Table } from "@/components/ui";
import { api, useAction, useKey } from "@/lib/api";
import { fileUrl } from "@/lib/files";
import { count, date, money } from "@/lib/format";

export default function Upload() {
  const { busy, error, run } = useAction(), [key, renew] = useKey();
  const [ids, setIds] = useState<string[] | null>(null), [sent, setSent] = useState(0);
  if (sent) return <><Head title="Invoices queued" /><Note kind="ok"><span>{count(sent)} invoices are queued. They go out one by one, within your daily limit.</span><Link href="/app/emails">See progress</Link></Note></>;
  if (ids) return <><Head title={`${count(ids.length)} drafts created`} sub="Check them first, or send them all now." />
    <div><Link className="btn" href="/app/invoices?status=draft">Look at the drafts</Link></div>
    <section className="section"><h2>Send all {count(ids.length)}</h2><SendPanel ids={ids} onSent={setSent} /></section></>;
  return <>
    <Head title="Upload invoices" sub="One row makes one invoice. Nothing is sent until you confirm." back={["/app/invoices", "Back to invoices"]} />
    <CsvSteps path="/csv" sample={<p className="help"><a href={fileUrl("/csv/template")} download>Download an empty file with the right columns</a>. Write dates as day/month/year, and leave the tax columns empty if you charge no tax.</p>}>{({ preview, good, bad, body, nav }) => {
      const blocked = good.filter((r) => r.blocked).length;
      const create = () => run(async () => { const r = await api("POST", "/csv/create", { ...body, key, skip_errors: true }); renew(); setIds(r.ids); });
      return <>
        <p><strong>{count(good.length)}</strong> of {count(preview.rows.length)} rows are ready, {money(preview.total, preview.currency)} in total.</p>
        <BadRows rows={bad} />
        {blocked > 0 && <Note kind="warn"><span>{count(blocked)} {blocked === 1 ? "client has" : "clients have"} opted out or bounced before. Their drafts can be created, but not emailed.</span></Note>}
        <ErrorNote error={error} />
        <div className="row"><Button main busy={busy} disabled={!good.length} onClick={create}>Create {count(good.length)} drafts{bad.length > 0 && ` and skip ${count(bad.length)}`}</Button>{nav}</div>
        {good.length > 0 && <section className="stack"><h2>Preview</h2>
          <Table caption="Rows that are ready" rows={good.map((r) => ({ ...r, id: r.row }))} columns={[
            { label: "Client", main: true, cell: (r: any) => <>{r.client_name}<span className="sub">{r.client_email}</span></> },
            { label: "Description", cell: (r: any) => r.description }, { label: "Date", cell: (r: any) => date(r.issue_date) },
            { label: "Due", cell: (r: any) => date(r.due_date) }, { label: "Tax", right: true, cell: (r: any) => r.tax_rate === "0" ? "None" : `${r.tax_rate}%` }, { label: "Total", right: true, cell: (r: any) => <span className="fig">{money(r.total, preview.currency)}</span> }]} /></section>}
      </>;
    }}</CsvSteps>
  </>;
}
