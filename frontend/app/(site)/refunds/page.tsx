import type { Metadata } from "next";
import { Updated, WriteToUs } from "@/components/company";

export const metadata: Metadata = { title: "Refunds | Clivoy", description: "How to ask Clivoy for a refund." };

export default function Refunds() {
  return <main className="container pub prose"><h1>Refunds</h1><Updated />
    <p>Payments for Clivoy are made directly to us, so refunds are also handled by us. To ask for one, please <WriteToUs />. Give your business name and payment reference.</p>
    <p>For a refund on something you bought with an invoice sent through Clivoy, contact the business that sent it. We do not receive that money.</p></main>;
}
