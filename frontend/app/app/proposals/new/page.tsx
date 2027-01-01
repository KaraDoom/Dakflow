"use client";
import { ProposalForm } from "@/components/proposals";
import { Head, Load } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function New() {
  const biz = useApi("/settings");
  return <><Head title="Create proposal" back={["/app/proposals", "Back to proposals"]} /><Load from={biz}>{(b) => <ProposalForm biz={b} />}</Load></>;
}
