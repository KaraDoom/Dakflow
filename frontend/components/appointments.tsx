"use client";
import Link from "next/link";
import { useState } from "react";
import { Tabs } from "@/components/shell";
import { Button, Field, Head } from "@/components/ui";
import { useApi } from "@/lib/api";
import { span } from "@/lib/format";

export function AppointmentsHead() {
  const me = useApi("/me");
  return <><Head title="Appointments"><Link className="btn" href="/app/appointments/settings">Booking settings</Link>{me.data && !me.data.features_off.includes("bulk") && <Link className="btn" href="/app/appointments/upload">Upload CSV</Link>}<Link className="btn btn--main" href="/app/appointments/new">Add appointment</Link></Head>
    <Tabs label="Appointments" links={[["/app/appointments", "List"], ["/app/appointments/calendar", "Calendar"]]} /></>;
}

/** One email address on each line, or with commas. */
export const guestList = (text: string) => [...new Set(text.split(/[\s,;]+/).filter(Boolean))].map((email) => ({ email }));
export function GuestsField({ value, onChange, error }: { value: string; onChange: (v: string) => void; error?: string }) {
  return <Field label="More people" optional error={error} help="Their email addresses, up to 15. They get the same emails, but cannot change the appointment."><textarea rows={2} value={value} autoCapitalize="none" spellCheck={false} onChange={(e) => onChange(e.target.value)} /></Field>;
}
/** How many emails a booking uses, in words. */
export const usesText = (reminders: number[], people: number) => `This uses ${people * (1 + reminders.length)} ${people * (1 + reminders.length) === 1 ? "email" : "emails"}: the confirmation${reminders.length ? ` and ${reminders.length === 1 ? `a reminder ${span(reminders[0])} before` : `${reminders.length} reminders`}` : ""}${people > 1 ? ` for ${people} people` : ""}.`;

/** Something the business writes to the client in the email about a change. */
export function useMessage() {
  const [text, setText] = useState("");
  return { text, clear: () => setText(""), field: <Field label="Message to the client" optional><textarea rows={2} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} /></Field> };
}
