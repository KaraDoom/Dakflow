import type { Metadata } from "next";
import "@fontsource-variable/hanken-grotesk";
import "@fontsource/geist-mono/400.css";
import { NAV_SCRIPT } from "@/lib/nav";
import "./globals.css";

export const metadata: Metadata = {
  title: "Clivoy | From proposal to paid, from your own email",
  description: "Send proposals, bookings, invoices and invitations from your own email account. Made for small businesses.",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return <html lang="en-IN" suppressHydrationWarning><head><script dangerouslySetInnerHTML={{ __html: NAV_SCRIPT }} /></head><body>{children}</body></html>;
}
