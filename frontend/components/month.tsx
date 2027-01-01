"use client";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { Load } from "@/components/ui";
import { useApi } from "@/lib/api";
import { addDays, addMonths, dayIn, longDay, monthName, time, weeks, zoneLabel } from "@/lib/format";

const WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** A month of days, then the free times of the chosen day. `zone` is the clock that the visitor reads, and the days follow it. */
export function MonthPicker({ path, zone, ahead, value, onChange }: { path: string; zone: string; ahead: number; value: string; onChange: (start: string) => void }) {
  const today = dayIn(new Date(), zone), now = today.slice(0, 7), last = addDays(today, ahead).slice(0, 7);
  const [month, setMonth] = useState(now), [picked, pick] = useState(""), [looked, setLooked] = useState(false), name = useId();
  // One day more on each side, because a day there can be another day here.
  const from = useApi<{ days: Record<string, string[]> }>(`${path}${path.includes("?") ? "&" : "?"}first=${addDays(`${month}-01`, -1)}&days=33`);
  const free: Record<string, string[]> = {};
  for (const t of Object.values(from.data?.days ?? {}).flat().sort()) { const d = dayIn(t, zone); if (d.startsWith(month)) (free[d] ??= []).push(t); }
  const days = Object.keys(free), open = free[picked] ? picked : "";
  const go = (n: number) => { setMonth(addMonths(month, n)); pick(""); onChange(""); setLooked(true); };
  useEffect(() => { pick(""); onChange(""); setMonth(now); setLooked(false); }, [path, zone]);
  // At the end of a month there is often nothing left in it, so start with the next one.
  useEffect(() => { if (from.data && !looked && month === now && now < last && !days.length) { setMonth(addMonths(month, 1)); setLooked(true); } }, [from.data]);
  return <div className="when">
    <div className="month">
      <div className="month__top"><p className="month__name" id={`${name}m`} aria-live="polite">{monthName(month)}</p>
        <div className="row"><button type="button" className="icon" aria-label="Month before" disabled={month <= now} onClick={() => go(-1)}><ChevronLeft /></button>
          <button type="button" className="icon" aria-label="Month after" disabled={month >= last} onClick={() => go(1)}><ChevronRight /></button></div></div>
      <Load from={from}>{() => <><div className="month__days" role="group" aria-labelledby={`${name}m`}>
        {WEEK.map((w) => <span key={w} className="month__week" aria-hidden="true">{w}</span>)}
        {weeks(month).map((d, n) => d ? <button type="button" key={d} className="date" disabled={!free[d]} aria-pressed={d === open} aria-label={longDay(`${d}T12:00:00Z`, "UTC")} onClick={() => { pick(d); onChange(""); }}>{Number(d.slice(8))}</button> : <span key={`x${n}`} />)}</div>
        {!days.length && <p className="muted">No free times in {monthName(month)}.</p>}</>}</Load>
    </div>
    {open && <fieldset className="field month__times"><legend>{longDay(`${open}T12:00:00Z`, "UTC")}<span className="opt"> {zoneLabel(zone, free[open][0])}</span></legend>
      <div className="slots">{free[open].map((t) => <label key={t} className="slot"><input type="radio" name={name} value={t} checked={value === t} onChange={() => onChange(t)} /><span>{time(t, zone)}</span></label>)}</div></fieldset>}
  </div>;
}
