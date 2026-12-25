"use client";
import Link from "@/components/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AccountField, useAccounts } from "@/components/send";
import { DateAndTime } from "@/components/moment";
import { Button, Empty, ErrorNote, Field, Head, Load } from "@/components/ui";
import { api, useAction, useApi, useKey } from "@/lib/api";
import { length } from "@/lib/format";

export default function NewAppointment() {
  const from = useApi("/calendar");
  return <><Head title="Add appointment" sub="The client gets a confirmation with a calendar invite, and a reminder 24 hours before." back={["/app/appointments", "Back to appointments"]} />
    <Load from={from}>{(d) => { const services = d.services.filter((s: any) => s.active);
      return services.length ? <Form calendar={d} services={services} /> : <Empty title="Add a service first"><p className="muted">A service has a name and a length, such as “Haircut, 30 minutes”.</p><Link className="btn" href="/app/appointments/settings">Booking settings</Link></Empty>; }}</Load></>;
}

function Form({ calendar, services }: { calendar: any; services: any[] }) {
  const router = useRouter(), accounts = useAccounts(calendar.smtp_account_id ?? ""), { busy, error, run, clear } = useAction(), [key] = useKey();
  const [f, setF] = useState({ service_id: services[0].id, client_name: "", client_email: "", client_phone: "", note: "" }), [start, setStart] = useState("");
  const on = (k: keyof typeof f) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const wrong = (k: string) => error?.field === k ? error.message : undefined;
  return <form className="form" noValidate onChange={() => error && clear()} onSubmit={(e) => { e.preventDefault(); run(async () => {
    const r = await api("POST", "/appointments", { ...f, start, smtp_account_id: accounts.chosen, key }); router.push(`/app/appointments/${r.id}`); }); }}>
    <h2>Time</h2>
    <Field label="Service"><select {...on("service_id")}>{services.map((s) => <option key={s.id} value={s.id}>{s.name}, {length(s.minutes)}</option>)}</select></Field>
    <DateAndTime service={f.service_id} zone={calendar.timezone} onChange={setStart} />
    <h2>Client</h2>
    <Field label="Name" error={wrong("client_name")}><input {...on("client_name")} autoComplete="off" /></Field>
    <div className="two"><Field label="Email" error={wrong("client_email")}><input {...on("client_email")} type="email" autoComplete="off" /></Field>
      <Field label="Phone" optional error={wrong("client_phone")}><input {...on("client_phone")} type="tel" autoComplete="off" /></Field></div>
    <Field label="Private note" optional help="Only you see this."><textarea {...on("note")} rows={2} /></Field>
    <h2>Emails</h2>
    <AccountField from={accounts} />
    <p className="small muted">This uses 2 emails: the confirmation and the reminder. An appointment less than 24 hours away uses 1.</p>
    <ErrorNote error={error} />
    <div><Button main type="submit" busy={busy} disabled={!start || !accounts.chosen}>Book and email the client</Button></div>
  </form>;
}
