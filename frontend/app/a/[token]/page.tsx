import type { Metadata } from "next";
import { Gone, PublicFrame, publicUrl } from "@/components/public";
import { fromApi } from "@/lib/server";
import { Manage } from "./manage";

export const metadata: Metadata = { title: "Your appointment", robots: { index: false, follow: false } };

export default async function Page({ params }: { params: Promise<{ token: string }> }) {
  const token = encodeURIComponent((await params).token);
  const d = await fromApi(`/public/appointments/${token}`);
  if (!d) return <Gone what="appointment" />;
  return <PublicFrame page={publicUrl(`/a/${token}`)}><Manage token={token} start={d} /></PublicFrame>;
}
