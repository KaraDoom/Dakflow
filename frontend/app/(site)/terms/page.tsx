import type { Metadata } from "next";
import { Updated, WriteToUs } from "@/components/company";
import Link from "@/components/link";
import { owner as ownerOf } from "@/lib/company";
import { currentCompany } from "@/lib/current-company";

export const metadata: Metadata = { title: "Terms of use | Clivoy", description: "The rules for using Clivoy." };

export default async function Terms() {
  const c = await currentCompany(), owner = ownerOf(c);
  return <main className="container pub prose"><h1>Terms of use</h1><Updated on={c.policies_updated} />
    <p>These terms are between you and {owner ? `${owner}, which runs Clivoy` : "Clivoy"}. By using Clivoy, you agree to them. If you use it for a business, you confirm that you may agree for that business.</p>
    <h2>Accounts</h2><p>We open accounts after we have checked your business and received your payment. Give us correct details and keep them up to date. Each business has one login. Keep your password private, and tell us at once if someone else may know it.</p>
    <h2>Plans and payment</h2><p>Our prices are on the <Link href="/#pricing">home page</Link>. You pay us directly, in advance. Plans do not renew by themselves. Plan emails that you do not use expire at the end of each plan month. Extra emails can be used only while a plan is active. See also <Link href="/refunds">refunds</Link>.</p>
    <h2>What you may send</h2><ul><li>Send only to people who expect to hear from your business, such as your clients and guests.</li><li>Do not send advertising to bought or copied lists.</li><li>Do not send anything false, illegal or harmful, or pretend to be someone else.</li><li>Follow the rules of your own email provider.</li></ul>
    <h2>Your content and your clients’ details</h2><p>What you add to Clivoy stays yours. You let us store and send it so that we can provide the service. You must have the right to use the details of the people you add, and you are responsible for telling them how you use those details. Our <Link href="/privacy">privacy policy</Link> says how we handle them.</p>
    <h2>Proposals and invoices</h2><p>Clivoy calculates tax from the rates and details that you enter. You are responsible for what your documents say, for using the right tax, and for checking that you may issue them. Government e-invoicing, such as IRN in India, is not included. Accepting a proposal online is a simple acceptance, not a certified electronic signature. Any agreement or payment is between you and your client. We do not receive that money.</p>
    <h2>Email counting</h2><p>One email is one message to one person that your email provider accepted. Messages that bounce later, and messages you send again, are counted. Messages refused by the provider are not.</p>
    <h2>Delivery and sending limits</h2><p>Your emails go out through your own provider. We show its answer, but we cannot promise that an email reaches the inbox. New email accounts can send only a few emails a day at first, and we may slow or pause sending to protect it.</p>
    <h2>Availability</h2><p>We work to keep Clivoy running, but we cannot promise that it is always available or free of mistakes. Keep your own copies of important documents.</p>
    <h2>Our responsibility</h2><p>As far as the law allows, we are not responsible for lost profit, lost business or other indirect loss from using Clivoy. Nothing in these terms limits rights or responsibility that the law does not allow us to limit.</p>
    <h2>Stopping an account</h2><p>You can stop using Clivoy at any time and ask us to close your account. We may pause sending, remove a page or suspend an account that breaks these rules or harms other people. We will tell you why, unless the law does not let us.</p>
    <h2>Changes</h2><p>If we change these terms, we put the new version here with a new date. If a change matters for your account, we will email you before it starts.</p>
    {c.law && <><h2>Law</h2><p>The law of {c.law} applies to these terms.{c.courts && ` Disputes go to the courts of ${c.courts}.`}</p></>}
    <h2>Questions</h2><p>For questions about these terms, please <WriteToUs email={c.email} />.</p></main>;
}
