import type { Metadata } from "next";
import { Gone, PublicFrame, publicUrl } from "@/components/public";
import { fromApi } from "@/lib/server";
import { Booking } from "./booking";

export const metadata: Metadata = { title: "Book an appointment", robots: { index: false, follow: false } };

export default async function Page({ params }: { params: Promise<{ token: string }> }) {
  const token = encodeURIComponent((await params).token), d = await fromApi(`/public/booking/${token}`);
  if (!d) return <Gone what="booking page" />;
  return <PublicFrame wide page={publicUrl(`/b/${token}`)}><Booking token={token} d={d} /></PublicFrame>;
}
