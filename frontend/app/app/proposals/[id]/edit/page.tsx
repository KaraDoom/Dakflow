"use client";
import { useParams } from "next/navigation";
import { ProposalForm, UploadForm } from "@/components/proposals";
import { Head, Load, Note } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function Edit() {
  const { id } = useParams<{ id: string }>(), from = useApi(`/proposals/${id}`), biz = useApi("/settings");
  return <Load from={from}>{(d) => { const start = { ...d.content, expires_on: d.expires_on }; return <>
    <Head title={`Edit ${d.title}`} back={[`/app/proposals/${id}`, "Back to proposal"]} />
    {d.can_edit ? <Load from={biz}>{(b) => d.source === "pdf" ? <UploadForm id={id} start={start} currency={b.currency} /> : <ProposalForm id={id} start={start} biz={b} />}</Load>
      : <Note><span>This version was already sent, so it cannot be changed. Make a new version instead.</span></Note>}</>; }}</Load>;
}
