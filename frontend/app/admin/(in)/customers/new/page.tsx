"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { NEW_PAYMENT, PaymentFields, paymentBody } from "@/components/payment";
import { Button, ErrorNote, Field, Head } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";

export default function NewCustomer() {
  const router = useRouter(), application = useSearchParams().get("application"), { busy, error, run } = useAction();
  const { data: a } = useApi(application ? `/admin/applications/${application}` : null);
  const [f, setF] = useState<any>({ name: "", contact_name: "", email: "", phone: "", address: "" }), [pay, setPay] = useState<any>(NEW_PAYMENT);
  useEffect(() => { if (a) { setF({ name: a.business_name, contact_name: a.contact_name, email: a.email, phone: a.phone, address: a.city }); setPay((p: any) => ({ ...p, plan_code: a.plan_code })); } }, [a]);
  const on = (k: string) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const wrong = (k: string) => error?.field === k ? error.message : undefined;
  return <><Head title="Create customer" sub="They get an email with a link to set their own password. You never see it." back={["/admin/applications", "Back to applications"]} />
    <form className="form" noValidate onSubmit={(e) => { e.preventDefault(); run(async () => {
      const r = await api("POST", "/admin/customers", { ...f, application_id: application, payment: paymentBody(pay) }); router.push(`/admin/customers/${r.id}`); }); }}>
      <h2>Business</h2>
      <Field label="Business name" error={wrong("name")}><input {...on("name")} /></Field>
      <div className="two"><Field label="Contact person" optional><input {...on("contact_name")} /></Field><Field label="Phone" optional><input {...on("phone")} type="tel" /></Field></div>
      <Field label="Email" help="They sign in with this." error={wrong("email")}><input {...on("email")} type="email" /></Field>
      <Field label="Address" optional><textarea {...on("address")} rows={2} /></Field>
      <h2>Payment received</h2><PaymentFields first value={pay} onChange={setPay} error={error} />
      <ErrorNote error={error} /><div><Button main type="submit" busy={busy}>Create and email the link</Button></div>
    </form></>;
}
