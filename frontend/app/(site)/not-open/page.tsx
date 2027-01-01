import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { WriteToUs } from "@/components/company";
import { currentCompany } from "@/lib/current-company";

export const metadata: Metadata = { title: "Accounts are not open yet | Clivoy", robots: { index: false, follow: false } };

/** Shown in place of every page that needs the app, on a website that runs without it. See next.config.mjs. */
export default async function NotOpen() {
  if (!process.env.SITE_ONLY) notFound();
  return <main className="narrow"><h1>Accounts are not open yet</h1>
    <p>You cannot sign in, apply or open a client’s link on this website yet.</p>
    <p>To ask for an account, or if you have a question, please <WriteToUs {...await currentCompany()} />.</p></main>;
}
