"use client";
import { Button } from "@/components/ui";

export type Spans = [string, string][];
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
export const NO_HOURS: Spans[] = DAYS.map(() => []);

export function SpansField({ name, value, onChange }: { name: string; value: Spans; onChange: (v: Spans) => void }) {
  const set = (n: number, v: [string, string]) => onChange(value.map((x, i) => i === n ? v : x));
  return <div className="stack stack--tight">{value.map(([a, b], n) => <div className="row" key={n}>
    <input className="input" type="time" aria-label={`${name}, opens`} value={a} onChange={(e) => set(n, [e.target.value, b])} /><span>to</span>
    <input className="input" type="time" aria-label={`${name}, closes`} value={b} onChange={(e) => set(n, [a, e.target.value])} />
    {n > 0 ? <Button onClick={() => onChange(value.filter((_, i) => i !== n))}>Remove</Button> : value.length < 3 && <Button onClick={() => onChange([...value, ["19:00", "21:00"]])}>Add more hours</Button>}</div>)}</div>;
}

export function WeekField({ value: hours, onChange }: { value: Spans[]; onChange: (v: Spans[]) => void }) {
  const change = (day: number, v: Spans) => onChange(hours.map((h, n) => n === day ? v : h));
  return <ul className="hours">{DAYS.map((name, d) => <li key={name}>
    <label className="check"><input type="checkbox" checked={hours[d].length > 0} onChange={(e) => change(d, e.target.checked ? [["10:00", "18:00"]] : [])} /><span>{name}</span></label>
    {hours[d].length ? <SpansField name={name} value={hours[d]} onChange={(v) => change(d, v)} /> : <span className="muted check">Closed</span>}</li>)}</ul>;
}
