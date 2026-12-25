import type { Metadata } from "next";
import { Gone, PublicFrame, publicUrl } from "@/components/public";
import { SamplePage } from "@/components/sample";
import { DEMO } from "@/lib/files";
import { fromApi } from "@/lib/server";
import { InvitationView } from "./view";

export const metadata: Metadata = { title: "Invitation", robots: { index: false, follow: false } };

export default async function Page({ params }: { params: Promise<{ token: string }> }) {
  const token = encodeURIComponent((await params).token);
  if (DEMO) return <SamplePage kind="v" token={token} />;
  const d = await fromApi(`/public/invitations/${token}`);
  if (!d) return <Gone what="invitation" />;
  return <PublicFrame page={publicUrl(`/v/${token}`)}><InvitationView token={token} d={d} /></PublicFrame>;
}
