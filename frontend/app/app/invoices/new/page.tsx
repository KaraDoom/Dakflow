"use client";
import { InvoiceForm } from "@/components/invoices";
import { Head } from "@/components/ui";

export default function New() {
  return <><Head title="Create invoice" sub="For businesses that do not charge GST." back={["/app/invoices", "Back to invoices"]} /><InvoiceForm /></>;
}
