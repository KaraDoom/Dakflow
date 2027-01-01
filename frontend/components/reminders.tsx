"use client";
import { span } from "@/lib/format";

const TIMES = [15, 30, 60, 120, 1440, 2880, 10080], MOST = 4;

export function RemindersField({ value, onChange, help }: { value: number[]; onChange: (v: number[]) => void; help: string }) {
  return <fieldset className="field"><legend>Email reminders</legend><div className="chips">{[...new Set([...TIMES, ...value])].sort((a, b) => a - b).map((m) => { const on = value.includes(m);
    return <label key={m} className="slot"><input type="checkbox" checked={on} disabled={!on && value.length >= MOST} onChange={() => onChange(on ? value.filter((x) => x !== m) : [...value, m].sort((a, b) => a - b))} /><span>{span(m)} before</span></label>; })}</div>
    <p className="help">{help}</p></fieldset>;
}
