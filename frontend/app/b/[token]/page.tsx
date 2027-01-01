import { redirect } from "next/navigation";
import { Gone } from "@/components/public";
import { fromApi } from "@/lib/server";

/** Booking links from before the pages had a name. */
export default async function Page({ params, searchParams }: { params: Promise<{ token: string }>; searchParams: Promise<{ proposal?: string | string[] }> }) {
  const d = await fromApi(`/public/booking/${encodeURIComponent((await params).token)}`), proposal = (await searchParams).proposal;
  if (!d) return <Gone what="booking page" />;
  redirect(`/book/${d.slug}${typeof proposal === "string" ? `?proposal=${encodeURIComponent(proposal.slice(0, 80))}` : ""}`);
}
