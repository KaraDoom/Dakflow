"use client";
import { useEffect } from "react";
import { Field } from "@/components/ui";
import { useApi } from "@/lib/api";
import { price, today } from "@/lib/format";

export const NEW_PAYMENT = { kind: "plan", plan_code: "", interval: "monthly", start: "after", packs: "1", amount: "", paid_on: today(), method: "Bank transfer", reference: "", note: "" };

/** The usual price for what was chosen, in text. It can be changed before saving. */
function usual(site: any, p: any): string {
  const times = (v: string, n: number) => { const paise = BigInt(v.replace(".", "")) * BigInt(n); return `${paise / 100n}.${String(paise % 100n).padStart(2, "0")}`; };
  if (p.kind === "smtp_setup") return site.plans.smtp_setup_price;
  if (p.kind === "extra") return times(site.plans.extra.price, Math.max(1, Number(p.packs) || 1));
  const plan = site.plans.plans.find((x: any) => x.code === p.plan_code);
  return plan ? times(plan.monthly_price, p.interval === "yearly" ? site.plans.yearly_months_charged : 1) : "";
}

export function PaymentFields({ value: p, onChange, first, error }: { value: any; onChange: (p: any) => void; first?: boolean; error?: { field?: string; message: string } | null }) {
  const { data: site } = useApi("/public/site");
  // The plan can come from the application, or the choice can be made before the prices arrive.
  useEffect(() => { const amount = site && !p.amount ? usual(site, p) : ""; if (amount) onChange({ ...p, amount }); }, [site, p.plan_code]);
  const on = (k: string) => ({ name: k, value: p[k], onChange: (e: any) => onChange({ ...p, [k]: e.target.value }) });
  const priced = (k: string) => ({ name: k, value: p[k], onChange: (e: any) => { const next = { ...p, [k]: e.target.value }; onChange({ ...next, amount: site ? usual(site, next) : p.amount }); } });
  const wrong = (k: string) => error?.field?.endsWith(k) ? error.message : undefined;
  return <>
    {!first && <Field label="Payment for"><select {...priced("kind")}><option value="plan">Plan</option><option value="extra">Extra emails</option><option value="smtp_setup">SMTP set-up</option></select></Field>}
    {p.kind === "plan" && <div className="two">
      <Field label="Plan" error={wrong("plan_code")}><select {...priced("plan_code")}><option value="">Choose a plan</option>{site?.plans.plans.map((x: any) => <option key={x.code} value={x.code}>{x.name}, {price(x.monthly_price)} a month</option>)}</select></Field>
      <Field label="Paid for"><select {...priced("interval")}><option value="monthly">1 month</option><option value="yearly">12 months</option></select></Field></div>}
    {p.kind === "plan" && !first && <Field label="Starts" help="Starting now ends the current plan and its unused plan emails."><select {...on("start")}><option value="after">When the current plan ends</option><option value="now">Now</option></select></Field>}
    {p.kind === "extra" && <Field label={`Packs of ${site?.plans.extra.emails ?? 500} emails`}><input {...priced("packs")} inputMode="numeric" /></Field>}
    <div className="two"><Field label="Amount received ($)" error={wrong("amount")}><input {...on("amount")} inputMode="decimal" /></Field>
      <Field label="Date received" error={wrong("paid_on")}><input {...on("paid_on")} type="date" /></Field></div>
    <div className="two"><Field label="Method" error={wrong("method")}><select {...on("method")}>{["Bank transfer", "Card", "PayPal", "UPI", "Cash", "Cheque", "Other"].map((m) => <option key={m}>{m}</option>)}</select></Field>
      <Field label="Reference" error={wrong("reference")} help="The reference number of the payment."><input {...on("reference")} autoComplete="off" /></Field></div>
    <Field label="Note" optional><input {...on("note")} /></Field>
  </>;
}
export const paymentBody = (p: any) => ({ ...p, packs: Number(p.packs) || 1, amount: p.amount.trim() });
