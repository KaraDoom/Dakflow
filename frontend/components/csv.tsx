"use client";
import { ReactNode, useState } from "react";
import { Button, ErrorNote, Field, Table } from "@/components/ui";
import { api, useAction } from "@/lib/api";
import { count } from "@/lib/format";

/** Choose a file, match its columns, then see every row before anything is created. */
export function CsvSteps({ path, sample, children }: { path: string; sample?: ReactNode; children: (step: { preview: any; good: any[]; bad: any[]; body: { content: string; mapping: Record<string, string> }; nav: ReactNode }) => ReactNode }) {
  const { busy, error, run, clear } = useAction();
  const [file, setFile] = useState<any>(null), [map, setMap] = useState<Record<string, string>>({}), [preview, setPreview] = useState<any>(null);
  const read = (f?: File) => f && run(async () => {
    const form = new FormData(); form.append("file", f);
    const r = await api("POST", `${path}/read`, form);
    setFile({ name: f.name, ...r }); setMap(r.mapping); setPreview(null);
  });
  const check = () => run(async () => setPreview(await api("POST", `${path}/preview`, { content: file.content, mapping: map })));
  const again = <Button onClick={() => { clear(); setFile(null); setPreview(null); }}>Choose another file</Button>;
  const bad = preview?.rows.filter((r: any) => r.errors.length) ?? [], good = preview?.rows.filter((r: any) => !r.errors.length) ?? [];
  const pick = (f: any) => <Field key={f.name} label={f.label} optional={!f.required} help={map[f.name] && file.sample[0][map[f.name]] ? `First row: ${file.sample[0][map[f.name]]}` : undefined}>
    <select value={map[f.name] ?? ""} onChange={(e) => setMap({ ...map, [f.name]: e.target.value })}>
      <option value="">{f.required ? "Choose a column" : "Not in my file"}</option>{file.headers.map((h: string) => <option key={h}>{h}</option>)}</select></Field>;
  return <>
    <ErrorNote error={error} />
    {!file && <div className="form">
      <Field label="CSV file" help="Up to 500 rows. From Excel or Google Sheets, choose “Save as” or “Download” and then CSV."><input type="file" name="file" accept=".csv,text/csv" disabled={busy} onChange={(e) => read(e.target.files?.[0])} /></Field>
      {sample}</div>}
    {file && !preview && <div className="form">
      <p>{file.name} has {count(file.rows)} rows. Check that each field uses the right column.</p>
      {file.fields.filter((f: any) => !f.tax).map(pick)}
      {file.fields.some((f: any) => f.tax) && <details open={file.fields.some((f: any) => f.tax && file.mapping[f.name])}><summary>Tax columns (optional)</summary>
        <div className="form"><p className="help">A row without a tax rate has no tax. Use the CGST, SGST and IGST columns only for Indian GST.</p>{file.fields.filter((f: any) => f.tax).map(pick)}</div></details>}
      <div className="row"><Button main busy={busy} onClick={check}>Check rows</Button>{again}</div></div>}
    {preview && children({ preview, good, bad, body: { content: file.content, mapping: map }, nav: <><Button onClick={() => setPreview(null)}>Change columns</Button>{again}</> })}
  </>;
}

export function BadRows({ rows }: { rows: any[] }) {
  if (!rows.length) return null;
  return <section className="stack"><h2>{count(rows.length)} {rows.length === 1 ? "row needs" : "rows need"} fixing</h2>
    <Table caption="Rows with errors" rows={rows.map((r) => ({ ...r, id: r.row }))} columns={[{ label: "Row in file", main: true, cell: (r: any) => `Row ${r.row}` }, { label: "Problem", cell: (r: any) => r.errors.join(" ") }]} />
    <p className="small muted">Fix these in your file and upload it again, or continue without them.</p></section>;
}
