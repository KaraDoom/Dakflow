import type { Metadata } from "next";
import { Suspense } from "react";
import "@fontsource-variable/hanken-grotesk";
import "@fontsource/geist-mono/400.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "DakFlow | Send invoices from your own email",
  description: "DakFlow helps small businesses in India create invoices and send them from their own email account.",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return <html lang="en-IN"><body><Suspense>{children}</Suspense></body></html>;
}
