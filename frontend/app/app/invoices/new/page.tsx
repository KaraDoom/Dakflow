"use client";
import { InvoiceForm } from "@/components/invoices";
import { Head, Load } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function New() {
  const biz = useApi("/settings");
  return <><Head title="Create invoice" back={["/app/invoices", "Back to invoices"]} /><Load from={biz}>{(b) => <InvoiceForm biz={b} />}</Load></>;
}
