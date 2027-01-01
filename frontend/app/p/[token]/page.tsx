import type { Metadata } from "next";
import { Gone, PublicFrame, publicUrl } from "@/components/public";
import { SamplePage } from "@/components/sample";
import { DEMO } from "@/lib/files";
import { fromApi } from "@/lib/server";
import { ProposalView } from "./view";

export const metadata: Metadata = { title: "Proposal", robots: { index: false, follow: false } };

export default async function Page({ params }: { params: Promise<{ token: string }> }) {
  const token = encodeURIComponent((await params).token);
  if (DEMO) return <SamplePage kind="p" token={token} />;
  const d = await fromApi(`/public/proposals/${token}`);
  if (!d) return <Gone what="proposal" />;
  return <PublicFrame page={publicUrl(`/p/${token}`)}><ProposalView token={token} start={d} /></PublicFrame>;
}
