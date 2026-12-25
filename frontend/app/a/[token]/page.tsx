import type { Metadata } from "next";
import { Gone, PublicFrame, publicUrl } from "@/components/public";
import { SamplePage } from "@/components/sample";
import { DEMO } from "@/lib/files";
import { fromApi } from "@/lib/server";
import { Manage } from "./manage";

export const metadata: Metadata = { title: "Your appointment", robots: { index: false, follow: false } };

export default async function Page({ params }: { params: Promise<{ token: string }> }) {
  const token = encodeURIComponent((await params).token);
  if (DEMO) return <SamplePage kind="a" token={token} />;
  const d = await fromApi(`/public/appointments/${token}`);
  if (!d) return <Gone what="appointment" />;
  return <PublicFrame page={publicUrl(`/a/${token}`)}><Manage token={token} start={d} /></PublicFrame>;
}
