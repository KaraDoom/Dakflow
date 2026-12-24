"use client";
import { useEffect, useState } from "react";
import { Field } from "@/components/ui";
import { useApi } from "@/lib/api";
import { clockIn, dayIn, HOME, time } from "@/lib/format";

/** For the business: any day and time, with the free times of that day as a help. */
export function DateAndTime({ service, zone, onChange }: { service: string; zone: string; onChange: (start: string) => void }) {
  const [day, setDay] = useState(""), [clock, setClock] = useState("");
  const free = useApi<{ times: string[] }>(day ? `/appointments/times?service_id=${service}&day=${day}` : null);
  useEffect(() => onChange(day && clock ? `${day}T${clock}` : ""), [day, clock]);
  return <>
    <div className="two"><Field label="Date"><input type="date" name="day" min={dayIn(new Date(), zone)} value={day} onChange={(e) => setDay(e.target.value)} /></Field>
      <Field label="Start time" help={zone === HOME ? undefined : `In ${zone.replaceAll("_", " ")} time`}><input type="time" name="clock" value={clock} onChange={(e) => setClock(e.target.value)} /></Field></div>
    {free.data && (free.data.times.length ? <fieldset className="field"><legend>Free in your working hours</legend><div className="slots">{free.data.times.map((t) => { const c = clockIn(t, zone);
      return <label key={t} className="slot"><input type="radio" name="free" checked={clock === c} onChange={() => setClock(c)} /><span>{time(t, zone)}</span></label>; })}</div></fieldset>
      : <p className="help">No free time in your working hours on this day. You can still book any time that does not clash.</p>)}
  </>;
}
