import type { Metadata } from "next";
import { Updated, WriteToUs } from "@/components/company";
import { currentCompany } from "@/lib/current-company";

export const metadata: Metadata = { title: "Refunds | Clivoy", description: "How to ask Clivoy for a refund." };

export default async function Refunds() {
  const c = await currentCompany();
  return <main className="container pub prose"><h1>Refunds</h1><Updated on={c.policies_updated} />
    <p>Payments for Clivoy are made directly to us, so refunds are also handled by us.{c.refund_days && ` You can ask for a refund within ${c.refund_days} days of your payment. After that, we do not refund payments, unless the law says that we must.`} To ask for one, please <WriteToUs email={c.email} />. Give your business name and payment reference.</p>
    <p>For a refund on something you bought with an invoice sent through Clivoy, contact the business that sent it. We do not receive that money.</p></main>;
}
