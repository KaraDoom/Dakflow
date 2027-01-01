import "server-only";
import { fromApi } from "@/lib/server";

export type BookingProps = { params: Promise<{ path: string[] }>; searchParams: Promise<{ proposal?: string | string[] }> };
/** The page of a business, /book/name, or of one of its meeting types, /book/name/type. */
export async function bookingPage({ params, searchParams }: BookingProps) {
  const [name, type = "", ...rest] = (await params).path.map((p) => encodeURIComponent(decodeURIComponent(p)));
  if (rest.length) return null;
  // The page of a proposal links here with its own token, so the appointment can show the proposal.
  const asked = (await searchParams).proposal, proposal = typeof asked === "string" ? asked.slice(0, 80) : "";
  const d = await fromApi(`/public/booking/${name}?proposal=${encodeURIComponent(proposal)}&type=${type}`);
  return d && { d, zones: d.zones as string[], type, proposal, path: type ? `${name}/${type}` : name };
}
