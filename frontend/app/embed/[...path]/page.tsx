import type { Metadata } from "next";
import { Booking } from "@/components/booking";
import { Gone, PublicFrame, publicUrl } from "@/components/public";
import { bookingPage, type BookingProps } from "@/lib/booking";

export const metadata: Metadata = { title: "Book an appointment", robots: { index: false, follow: false } };

/** The booking page for inside another website. */
export default async function Page(props: BookingProps) {
  const x = await bookingPage(props);
  if (!x) return <Gone what="booking page" />;
  return <PublicFrame wide inside page={publicUrl(`/book/${x.path}`)}><Booking key={x.path} {...x} inside /></PublicFrame>;
}
