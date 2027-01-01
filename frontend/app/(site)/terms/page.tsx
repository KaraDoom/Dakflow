import type { Metadata } from "next";
import { fromApi } from "@/lib/server";

export const metadata: Metadata = { title: "Terms | Clivoy", description: "The rules for using Clivoy." };

export default async function Terms() {
  const s = await fromApi("/public/site");
  return <main className="container pub prose"><h1>Terms</h1>
    <p>These terms are between you and {s.legal_name || "the operator of Clivoy"}. By using a Clivoy account, you agree to them.</p>
    <h2>Accounts</h2><p>We open accounts after we have checked your business and received your payment. Each business has one login. Keep your password private and tell us at once if someone else may know it.</p>
    <h2>What you may send</h2><ul><li>Send only to people who expect to hear from your business, such as your clients and guests.</li><li>Do not send advertising to bought or copied lists.</li><li>Do not send anything false, illegal or harmful, or pretend to be someone else.</li><li>Follow the rules of your own email provider.</li></ul>
    <h2>Invoices</h2><p>Clivoy makes invoices with or without tax. It calculates tax from the rates and details that you enter. You are responsible for what your invoices say, for using the right tax, and for checking that you may issue them. Government e-invoicing, such as IRN in India, is not included.</p>
    <h2>Email counting</h2><p>One email is one message to one person that your email provider accepted. Messages that bounce later, and messages you send again, are counted. Messages refused by the provider are not.</p>
    <h2>Delivery</h2><p>Your emails go out through your own provider. We show its answer, but we cannot promise that an email reaches the inbox.</p>
    <h2>Stopping an account</h2><p>We may pause sending, remove a page or suspend an account that breaks these rules or harms other people. We will tell you why.</p></main>;
}
