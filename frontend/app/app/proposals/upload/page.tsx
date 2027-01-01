"use client";
import { UploadForm } from "@/components/proposals";
import { Head, Load } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function Upload() {
  const biz = useApi("/settings");
  return <><Head title="Upload a proposal" back={["/app/proposals", "Back to proposals"]} /><Load from={biz}>{(b) => <UploadForm currency={b.currency} />}</Load></>;
}
