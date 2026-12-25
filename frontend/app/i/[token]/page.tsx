import type { Metadata } from "next";
import { Gone, PublicFrame, publicUrl } from "@/components/public";
import { SamplePage } from "@/components/sample";
import { DEMO } from "@/lib/files";
import { fromApi } from "@/lib/server";
import { InvoiceView } from "./view";

export const metadata: Metadata = { title: "Invoice", robots: { index: false, follow: false } };

export default async function Page({ params }: { params: Promise<{ token: string }> }) {
  const token = encodeURIComponent((await params).token);
  if (DEMO) return <SamplePage kind="i" token={token} />;
  const inv = await fromApi(`/public/invoices/${token}`);
  if (!inv) return <Gone what="invoice" />;
  return <PublicFrame page={publicUrl(`/i/${token}`)}><InvoiceView token={token} inv={inv} /></PublicFrame>;
}
