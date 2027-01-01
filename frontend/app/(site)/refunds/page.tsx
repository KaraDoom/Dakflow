import type { Metadata } from "next";
import { fromApi } from "@/lib/server";

export const metadata: Metadata = { title: "Refunds | Clivoy", description: "How to ask Clivoy for a refund." };

export default async function Refunds() {
  const s = await fromApi("/public/site");
  return <main className="container pub prose"><h1>Refunds</h1>
    <p>Payments for Clivoy are made directly to us, so refunds are also handled by us. To ask for one, contact us with your business name and payment reference{s.support_email && <> at <a href={`mailto:${s.support_email}`}>{s.support_email}</a></>}.</p>
    <p>For a refund on something you bought with an invoice sent through Clivoy, contact the business that sent it. We do not receive that money.</p></main>;
}
