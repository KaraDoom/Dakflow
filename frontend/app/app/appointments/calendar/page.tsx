"use client";
import Link from "next/link";
import { AppointmentsHead } from "@/components/appointments";
import { Button, Load, useQuery } from "@/components/ui";
import { useApi } from "@/lib/api";
import { addMonths, dayIn, longDay, monthName, time, today, weeks } from "@/lib/format";

export default function CalendarView() {
  const q = useQuery(), now = today().slice(0, 7), month = /^\d{4}-(0[1-9]|1[0-2])$/.test(q.get("month")) ? q.get("month") : now, cells = weeks(month), days = cells.filter(Boolean);
  const from = useApi(`/appointments/between?first=${days[0]}&last=${days.at(-1)}`, 30000), go = (n: number) => { const m = addMonths(month, n); q.set({ month: m === now ? "" : m }); };
  return <><AppointmentsHead />
    <div className="row row--between"><h2 aria-live="polite">{monthName(month)}</h2><div className="row"><Button onClick={() => go(-1)}>Earlier</Button>{month !== now && <Button onClick={() => q.set({ month: "" })}>This month</Button>}<Button onClick={() => go(1)}>Later</Button></div></div>
    <Load from={from}>{(d) => { const on: Record<string, any[]> = {}, special = Object.fromEntries(d.days.map((x: any) => [x.day, x]));
      for (const a of d.rows) (on[dayIn(a.starts_at, d.timezone)] ??= []).push(a);
      return <>{!d.rows.length && <p className="muted">No appointments in {monthName(month)}.</p>}<div className="plan">{["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((w) => <span key={w} className="plan__week" aria-hidden="true">{w}</span>)}
        {cells.map((day, n) => { const x = special[day], rows = on[day] ?? [];
          return <div key={day || `x${n}`} className="plan__day" data-off={!day || x && !x.hours.length} data-empty={!rows.length && !x} data-today={day === dayIn(new Date(), d.timezone)}>
            {day && <time className="plan__num" dateTime={day} aria-label={longDay(`${day}T12:00:00Z`, "UTC")}>{Number(day.slice(8))}</time>}
            {x && <span className="plan__note">{x.note || (x.hours.length ? "Other hours" : "Closed")}</span>}
            {rows.map((a) => <Link key={a.id} className="plan__item" data-ask={a.status === "pending" || !!a.requested_start} href={`/app/appointments/${a.id}`} title={`${a.client_name}, ${a.service}`}>{time(a.starts_at, d.timezone)} {a.client_name}</Link>)}</div>; })}</div></>; }}</Load></>;
}
