import type { Metadata } from "next";
import { Gone, PublicFrame, publicUrl } from "@/components/public";
import { SamplePage } from "@/components/sample";
import { DEMO } from "@/lib/files";
import { fromApi } from "@/lib/server";
import { Booking } from "./booking";

export const metadata: Metadata = { title: "Book an appointment", robots: { index: false, follow: false } };

export default async function Page({ params, searchParams }: { params: Promise<{ token: string }>; searchParams: Promise<{ proposal?: string | string[] }> }) {
  const token = encodeURIComponent((await params).token);
  // The page of a proposal links here with its own token, so the appointment can show the proposal.
  const asked = (await searchParams).proposal, proposal = typeof asked === "string" ? asked.slice(0, 80) : "", query = proposal && `?proposal=${encodeURIComponent(proposal)}`;
  if (DEMO) return <SamplePage kind="b" token={token} query={query} />;
  const d = await fromApi(`/public/booking/${token}${query}`);
  if (!d) return <Gone what="booking page" />;
  return <PublicFrame wide page={publicUrl(`/b/${token}`)}><Booking token={token} d={d} proposal={proposal} /></PublicFrame>;
}
