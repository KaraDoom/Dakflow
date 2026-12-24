"use client";
import { useParams } from "next/navigation";
import { InvoiceForm } from "@/components/invoices";
import { Head, Load, Note } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function Edit() {
  const { id } = useParams<{ id: string }>(), from = useApi(`/invoices/${id}`);
  return <Load from={from}>{(d) => <><Head title={`Edit ${d.number}`} back={[`/app/invoices/${id}`, "Back to invoice"]} />
    {d.can_edit ? <InvoiceForm id={id} start={d} /> : <Note><span>This invoice was already sent, so it cannot be changed.</span></Note>}</>}</Load>;
}
