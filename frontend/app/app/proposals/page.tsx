"use client";
import Link from "@/components/link";
import { useEffect, useState } from "react";
import { ProposalStatus } from "@/components/proposal";
import { Button, Empty, Field, Head, Load, Pager, Table, useQuery } from "@/components/ui";
import { useApi } from "@/lib/api";
import { date, money } from "@/lib/format";

const FILTERS = [["", "All proposals"], ["draft", "Drafts"], ["sent", "Sent"], ["accepted", "Accepted"], ["declined", "Declined"], ["expired", "Expired"]];

export default function Proposals() {
  const q = useQuery(), list = useApi(`/proposals?${q.string}`, 20000), [text, setText] = useState(q.get("q"));
  useEffect(() => { const t = setTimeout(() => { if (text !== q.get("q")) q.set({ q: text }); }, 350); return () => clearTimeout(t); }, [text]);
  return <>
    <Head title="Proposals"><Link className="btn" href="/app/proposals/upload">Upload PDF</Link><Link className="btn btn--main" href="/app/proposals/new">Create proposal</Link></Head>
    <div className="filters">
      <Field label="Search"><input type="search" name="q" placeholder="Title, client or email" value={text} onChange={(e) => setText(e.target.value)} /></Field>
      <Field label="Show"><select name="status" value={q.get("status")} onChange={(e) => q.set({ status: e.target.value })}>{FILTERS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></Field>
    </div>
    <Load from={list}>{(d) => d.rows.length ? <><Table caption="Proposals" rows={d.rows} columns={[
        { label: "Proposal", main: true, cell: (r: any) => <><Link href={`/app/proposals/${r.id}`}>{r.title}</Link><span className="sub">{r.client_name}</span></> },
        { label: "Expires", cell: (r: any) => date(r.expires_on) },
        { label: "Status", cell: (r: any) => <ProposalStatus of={r.state} /> },
        { label: "Total", right: true, cell: (r: any) => <span className="fig">{money(r.total, r.currency)}</span> }]} /><Pager more={d.more} /></>
      : q.get("q") || q.get("status") ? <Empty title="No proposal matches"><Button onClick={() => { setText(""); q.set({ q: "", status: "" }); }}>Clear search and filter</Button></Empty>
        : <Empty title="No proposals yet"><p className="muted">Write one here, or upload a PDF you already have. Your client can accept it online.</p></Empty>}</Load>
  </>;
}
