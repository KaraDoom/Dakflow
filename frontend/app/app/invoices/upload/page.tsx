"use client";
import Link from "next/link";
import { useState } from "react";
import { SendPanel } from "@/components/invoices";
import { Button, ErrorNote, Field, Head, Note, Table } from "@/components/ui";
import { api, useAction, useKey } from "@/lib/api";
import { count, date, money } from "@/lib/format";

export default function Upload() {
  const { busy, error, run, clear } = useAction(), [key, renew] = useKey();
  const [file, setFile] = useState<any>(null), [map, setMap] = useState<Record<string, string>>({});
  const [preview, setPreview] = useState<any>(null), [ids, setIds] = useState<string[] | null>(null), [sent, setSent] = useState(0);
  const read = (f?: File) => f && run(async () => {
    const form = new FormData(); form.append("file", f);
    const r = await api("POST", "/csv/read", form);
    setFile({ ...r, name: f.name }); setMap(r.mapping); setPreview(null);
  });
  const check = () => run(async () => setPreview(await api("POST", "/csv/preview", { content: file.content, mapping: map })));
  const create = () => run(async () => {
    const r = await api("POST", "/csv/create", { content: file.content, mapping: map, key, skip_errors: true });
    renew(); setIds(r.ids);
  });
  const again = () => { clear(); setFile(null); setPreview(null); };
  const bad = preview?.rows.filter((r: any) => r.errors.length) ?? [], good = preview?.rows.filter((r: any) => !r.errors.length) ?? [];
  const blocked = good.filter((r: any) => r.blocked).length;

  if (sent) return <><Head title="Invoices queued" /><Note kind="ok"><span>{count(sent)} invoices are queued. They go out one by one, within your daily limit.</span><Link href="/app/emails">See progress</Link></Note></>;
  if (ids) return <><Head title={`${count(ids.length)} drafts created`} sub="Check them first, or send them all now." />
    <div><Link className="btn" href="/app/invoices?status=draft">Look at the drafts</Link></div>
    <section className="section"><h2>Send all {count(ids.length)}</h2><SendPanel ids={ids} onSent={setSent} /></section></>;
  return <>
    <Head title="Upload invoices" sub="One row makes one invoice. Nothing is sent until you confirm." back={["/app/invoices", "Back to invoices"]} />
    <ErrorNote error={error} />
    {!file && <div className="form">
      <Field label="CSV file" help="Up to 500 rows. From Excel or Google Sheets, choose “Save as” or “Download” and then CSV."><input type="file" name="file" accept=".csv,text/csv" disabled={busy} onChange={(e) => read(e.target.files?.[0])} /></Field>
      <p><a href="/api/csv/sample">Download a sample file</a></p></div>}
    {file && !preview && <div className="form">
      <p>{file.name} has {count(file.rows)} rows. Check that each field uses the right column.</p>
      {file.fields.map((f: any) => <Field key={f.name} label={f.label} optional={!f.required} help={map[f.name] && file.sample[0][map[f.name]] ? `First row: ${file.sample[0][map[f.name]]}` : undefined}>
        <select value={map[f.name] ?? ""} onChange={(e) => setMap({ ...map, [f.name]: e.target.value })}>
          <option value="">{f.required ? "Choose a column" : "Not in my file"}</option>{file.headers.map((h: string) => <option key={h}>{h}</option>)}</select></Field>)}
      <div className="row"><Button main busy={busy} onClick={check}>Check rows</Button><Button onClick={again}>Choose another file</Button></div></div>}
    {preview && <>
      <p><strong>{count(good.length)}</strong> of {count(preview.rows.length)} rows are ready, {money(preview.total)} in total.</p>
      {bad.length > 0 && <section className="stack"><h2>{count(bad.length)} {bad.length === 1 ? "row needs" : "rows need"} fixing</h2>
        <Table caption="Rows with errors" rows={bad.map((r: any) => ({ ...r, id: r.row }))} columns={[{ label: "Row in file", main: true, cell: (r: any) => `Row ${r.row}` }, { label: "Problem", cell: (r: any) => r.errors.join(" ") }]} />
        <p className="small muted">Fix these in your file and upload it again, or continue without them.</p></section>}
      {blocked > 0 && <Note kind="warn"><span>{count(blocked)} {blocked === 1 ? "client has" : "clients have"} opted out or bounced before. Their drafts can be created, but not emailed.</span></Note>}
      <div className="row"><Button main busy={busy} disabled={!good.length} onClick={create}>Create {count(good.length)} drafts{bad.length > 0 && ` and skip ${count(bad.length)}`}</Button>
        <Button onClick={() => setPreview(null)}>Change columns</Button><Button onClick={again}>Choose another file</Button></div>
      {good.length > 0 && <section className="stack"><h2>Preview</h2>
        <Table caption="Rows that are ready" rows={good.map((r: any) => ({ ...r, id: r.row }))} columns={[
          { label: "Client", main: true, cell: (r: any) => <>{r.client_name}<span className="sub">{r.client_email}</span></> },
          { label: "Description", cell: (r: any) => r.description }, { label: "Date", cell: (r: any) => date(r.issue_date) },
          { label: "Due", cell: (r: any) => date(r.due_date) }, { label: "Total", right: true, cell: (r: any) => <span className="fig">{money(r.total)}</span> }]} /></section>}
    </>}
  </>;
}
