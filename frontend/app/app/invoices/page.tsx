"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { InvoiceTable, SendPanel, sendable } from "@/components/invoices";
import { Button, Empty, Field, Head, Load, Note, Pager, useQuery } from "@/components/ui";
import { useApi } from "@/lib/api";
import { count } from "@/lib/format";

const FILTERS = [["", "All invoices"], ["draft", "Drafts"], ["queued", "Queued"], ["sent", "Sent"], ["failed", "Failed"], ["unknown", "Unclear"], ["unpaid", "Unpaid"], ["paid", "Paid"]];

export default function Invoices() {
  const q = useQuery(), me = useApi("/me"), list = useApi(`/invoices?${q.string}`, 20000);
  const [chosen, choose] = useState(new Set<string>()), [sending, setSending] = useState(false), [done, setDone] = useState("");
  const [text, setText] = useState(q.get("q"));
  useEffect(() => { const t = setTimeout(() => { if (text !== q.get("q")) q.set({ q: text }); }, 350); return () => clearTimeout(t); }, [text]);
  useEffect(() => choose(new Set()), [q.string]);
  const filtered = !!(q.get("q") || q.get("status"));
  const toggle = (id: string) => { const next = new Set(chosen); next.delete(id) || next.add(id); choose(next); };
  return <>
    <Head title="Invoices">{me.data && !me.data.features_off.includes("bulk") && <Link className="btn" href="/app/invoices/upload">Upload CSV</Link>}<Link className="btn btn--main" href="/app/invoices/new">Create invoice</Link></Head>
    <div className="filters">
      <Field label="Search"><input type="search" name="q" placeholder="Number, client or email" value={text} onChange={(e) => setText(e.target.value)} /></Field>
      <Field label="Show"><select name="status" value={q.get("status")} onChange={(e) => q.set({ status: e.target.value })}>{FILTERS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></Field>
    </div>
    {done && <Note kind="ok"><span>{done}</span><Link href="/app/emails">See progress</Link></Note>}
    <Load from={list}>{(d) => {
      const can = d.rows.filter(sendable);
      return d.rows.length ? <>
        {sending ? <SendPanel ids={[...chosen]} onCancel={() => setSending(false)} onSent={(n) => { setSending(false); choose(new Set()); setDone(`${count(n)} ${n === 1 ? "invoice is" : "invoices are"} queued.`); list.reload(); }} />
          : chosen.size > 0 && <div className="row"><Button main onClick={() => { setDone(""); setSending(true); }}>Send selected ({chosen.size})</Button>
            {chosen.size < can.length && <Button onClick={() => choose(new Set(can.map((r: any) => r.id)))}>Select all {can.length} unsent on this page</Button>}<Button onClick={() => choose(new Set())}>Clear</Button></div>}
        <InvoiceTable rows={d.rows} pick={can.length ? { chosen, toggle } : undefined} /><Pager more={d.more} />
      </> : filtered ? <Empty title="No invoice matches"><Button onClick={() => { setText(""); q.set({ q: "", status: "" }); }}>Clear search and filter</Button></Empty>
        : <Empty title="No invoices yet"><p className="muted">Create one with the form, or upload many from a CSV file.</p></Empty>;
    }}</Load>
  </>;
}
