"use client";
import { useEffect, useId, useState } from "react";
import { Button, Load } from "@/components/ui";
import { useApi } from "@/lib/api";
import { addDays, dayIn, HOME, longDay, time } from "@/lib/format";

/** Seven days at a time, then the free times of the chosen day. */
export function TimePicker({ path, zone, value, onChange }: { path: string; zone: string; value: string; onChange: (start: string) => void }) {
  const today = dayIn(new Date(), zone), [first, setFirst] = useState(today), [picked, pick] = useState(""), name = useId();
  const from = useApi<{ days: Record<string, string[]> }>(`${path}${path.includes("?") ? "&" : "?"}first=${first}`);
  const free = from.data?.days, open = free && (free[picked] ? picked : Object.keys(free).sort()[0]);
  const go = (n: number) => { setFirst(addDays(first, n)); pick(""); onChange(""); };
  useEffect(() => { pick(""); onChange(""); setFirst(today); }, [path]);
  return <div className="stack">
    <div className="row row--between"><p className="label" id={`${name}d`}>Choose a day</p>
      <div className="row"><Button disabled={first <= today} onClick={() => go(-7)}>Earlier</Button><Button onClick={() => go(7)}>Later</Button></div></div>
    <Load from={from}>{() => <>
      <div className="days" role="group" aria-labelledby={`${name}d`}>{Array.from({ length: 7 }, (_, n) => addDays(first, n)).map((d) => {
        const noon = d + "T12:00:00Z";
        return <button type="button" key={d} className="day" disabled={!free![d]} aria-pressed={d === open} aria-label={longDay(noon, "UTC")} onClick={() => { pick(d); onChange(""); }}>
          <span>{new Date(noon).toLocaleDateString("en-IN", { weekday: "short", timeZone: "UTC" })}</span><strong>{Number(d.slice(8))}</strong><span>{new Date(noon).toLocaleDateString("en-IN", { month: "short", timeZone: "UTC" })}</span></button>;
      })}</div>
      {open ? <fieldset className="field"><legend>Times on {longDay(open + "T12:00:00Z", "UTC")}{zone !== HOME && ` (${zone.replaceAll("_", " ")} time)`}</legend>
        <div className="slots">{free![open].map((t) => <label key={t} className="slot"><input type="radio" name={name} value={t} checked={value === t} onChange={() => onChange(t)} /><span>{time(t, zone)}</span></label>)}</div></fieldset>
        : <p>No free times in these seven days. Press Later to see more.</p>}
    </>}</Load>
  </div>;
}
