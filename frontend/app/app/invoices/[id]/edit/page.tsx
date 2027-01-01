"use client";
import { useParams } from "next/navigation";
import { InvoiceForm } from "@/components/invoices";
import { Head, Load, Note } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function Edit() {
  const { id } = useParams<{ id: string }>(), from = useApi(`/invoices/${id}`), biz = useApi("/settings");
  return <Load from={from}>{(d) => <><Head title={`Edit ${d.number}`} back={[`/app/invoices/${id}`, "Back to invoice"]} />
    {d.can_edit ? <Load from={biz}>{(b) => <InvoiceForm id={id} start={d} biz={d.proposal ? { ...b, currency: d.currency } : b} />}</Load> : <Note><span>This invoice was already sent, so it cannot be changed.</span></Note>}</>}</Load>;
}
