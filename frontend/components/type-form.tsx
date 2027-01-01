"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { NO_HOURS, WeekField } from "@/components/hours";
import { type Question, QuestionsEditor, readyQuestions } from "@/components/questions";
import { RemindersField } from "@/components/reminders";
import { MAKERS, type Way, WAYS } from "@/components/ways";
import { Button, ErrorNote, Field } from "@/components/ui";
import { api, useAction } from "@/lib/api";
import { length, span, symbol } from "@/lib/format";

const LENGTHS = [15, 20, 30, 45, 60, 90, 120], GAPS = [0, 5, 10, 15, 30, 45, 60, 90, 120], STEPS = [10, 15, 20, 30, 45, 60, 90, 120], NOTICE = [0, 60, 120, 240, 720, 1440, 2880, 4320, 10080], LIMITS = [0, 60, 120, 240, 720, 1440, 2880, 4320, 10080], AHEAD = [7, 14, 30, 60, 90, 180, 365];
const NEW = { name: "", minutes: 30, slug: "", description: "", ways: [{ kind: "phone", caller: "us" }] as Way[], price: "", show_payment: false, listed: true, hours: null, step_minutes: null, notice_minutes: null, days_ahead: null, per_day: null, gap_minutes: 0, needs_approval: false, client_moves: false, change_minutes: 0, questions: [] as Question[], reminders: [1440], after_url: "" };

/** A number out of a short list, and also one that is already saved but not on the list. */
function Pick({ label, value, onChange, list, name, usual, help }: { label: string; value: number | null; onChange: (v: number | null) => void; list: number[]; name: (n: number) => string; usual?: string; help?: string }) {
  return <Field label={label} help={help}><select value={value ?? ""} onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}>
    {usual && <option value="">{usual}</option>}{[...new Set([...list, ...(value === null ? [] : [value])])].sort((a, b) => a - b).map((n) => <option key={n} value={n}>{name(n)}</option>)}</select></Field>;
}

export function TypeForm({ d, start }: { d: any; start?: any }) {
  const router = useRouter(), { busy, error, run, clear } = useAction(), [f, setF] = useState<any>(start ? { ...start, price: start.price ?? "" } : NEW);
  const set = (part: any) => { setF((x: any) => ({ ...x, ...part })); if (error) clear(); };
  const on = (k: string) => ({ name: k, value: f[k] ?? "", onChange: (e: any) => set({ [k]: e.target.value }) }), wrong = (k: string) => error?.field === k ? error.message : undefined;
  const tick = (k: string, text: string, help?: string) => <label className="check"><input type="checkbox" checked={f[k]} onChange={(e) => set({ [k]: e.target.checked })} /><span>{text}{help && <span className="help" style={{ display: "block" }}>{help}</span>}</span></label>;
  const way = (kind: string) => f.ways.find((w: Way) => w.kind === kind) as Way | undefined, setWay = (kind: string, part: Partial<Way>) => set({ ways: f.ways.map((w: Way) => w.kind === kind ? { ...w, ...part } : w) });
  const host = d.url.replace(/^https?:\/\//, ""), before = (n: number) => n ? `${span(n)} before` : "Until it starts";
  const save = (e: React.FormEvent) => { e.preventDefault(); run(async () => {
    const { id, url, ...body } = f, data = { ...body, price: String(f.price).trim() || null, slug: f.slug || null, questions: readyQuestions(f.questions), active: true };
    if (start) await api("PUT", `/services/${start.id}`, data); else await api("POST", "/services", data);
    router.push("/app/appointments/settings"); }); };
  const phone = way("phone"), video = way("video"), place = way("in_person");
  return <form className="form" noValidate onSubmit={save}>
    <div className="two"><Field label="Name" error={wrong("name")} help="Clients see this, such as “First call”."><input {...on("name")} maxLength={100} autoComplete="off" /></Field>
      <Pick label="Length" value={f.minutes} onChange={(minutes) => set({ minutes })} list={LENGTHS} name={length} /></div>
    <fieldset className="field"><legend>How you meet</legend><p className="help">Choose more than one to let the client decide.</p>
      <ul className="ways">{Object.entries(WAYS).map(([kind, w]) => <li key={kind}><label className="check"><input type="checkbox" checked={!!way(kind)} onChange={(e) => set({ ways: e.target.checked ? [...f.ways, kind === "phone" ? { kind, caller: "us" } : { kind }] : f.ways.filter((x: Way) => x.kind !== kind) })} /><span>{w.name}</span></label>
        {kind === "phone" && phone && <div className="nest"><Field label="Who calls?"><select value={phone.caller ?? "us"} onChange={(e) => setWay(kind, { caller: e.target.value })}><option value="us">We call the client, who must give a number</option><option value="client">The client calls us</option></select></Field>
          {phone.caller === "client" && <Field label="Number to call" optional={!!d.business.phone} help={d.business.phone ? `Without one: ${d.business.phone}` : undefined}><input type="tel" value={phone.phone ?? ""} maxLength={30} onChange={(e) => setWay(kind, { phone: e.target.value })} /></Field>}</div>}
        {kind === "video" && video && <div className="nest">
          {(Object.keys(d.makers).length > 0 || video.make) ? <Field label="Video link" error={wrong("ways")}><select value={video.make ?? ""} onChange={(e) => setWay(kind, { make: e.target.value, link: "" })}><option value="">My own link</option>{Object.keys(MAKERS).filter((m) => d.makers.includes(m) || m === video.make).map((m) => <option key={m} value={m}>A new {MAKERS[m]} link for each meeting</option>)}</select></Field>
            : d.can_connect && <p className="help">To get a new link for each meeting, connect Google, Outlook or Zoom under <Link href="/app/appointments/settings/connections">Calendar and video</Link>.</p>}
          {!video.make && <Field label="Link to your video room" optional help="From Google Meet, Zoom, Teams or another app. Only clients with a booking see it. Without one, you send the link later."><input type="url" inputMode="url" placeholder="https://" value={video.link ?? ""} onChange={(e) => setWay(kind, { link: e.target.value })} /></Field>}</div>}
        {kind === "in_person" && place && <div className="nest"><Field label="Address" optional={!!d.business.address} help={d.business.address ? "Without one, your address from Settings." : undefined}><textarea rows={2} maxLength={300} value={place.address ?? ""} onChange={(e) => setWay(kind, { address: e.target.value })} /></Field></div>}
        {kind === "client_place" && way(kind) && <p className="nest help">The client gives the address when booking.</p>}</li>)}</ul></fieldset>
    <Field label="Description" optional help="What the meeting is about, and what to bring."><textarea {...on("description")} rows={3} maxLength={1000} /></Field>
    <div className="two"><Field label={`Price (${symbol(d.currency).trim()})`} optional error={wrong("price") && "Use a number such as 500 or 49.50."}><input {...on("price")} inputMode="decimal" autoComplete="off" /></Field></div>
    {f.price && (d.can_pay ? tick("show_payment", "Show how to pay after booking", "Your UPI code or payment link from Settings. Clivoy does not check if they paid.") : <p className="help">To show how to pay, add a UPI ID or a payment link in <Link href="/app/settings">Settings</Link>.</p>)}
    <RemindersField value={f.reminders} onChange={(reminders) => set({ reminders })} help="Each reminder uses 1 email for each person." />

    <details className="more"><summary>Questions for the client</summary><div className="form"><QuestionsEditor value={f.questions} onChange={(questions) => set({ questions })} known="Name, email and phone are always there. You can add up to 15 more." /></div></details>
    <details className="more"><summary>When it can be booked</summary><div className="form">
      <div className="two"><Pick label="Break after each meeting" value={f.gap_minutes} onChange={(v) => set({ gap_minutes: v ?? 0 })} list={GAPS} name={(n) => n ? span(n) : "No break"} /><Pick label="A new time every" value={f.step_minutes} onChange={(v) => set({ step_minutes: v })} list={STEPS} name={span} usual={`${f.minutes >= 30 ? 30 : 15} minutes (usual)`} /></div>
      <div className="two"><Pick label="Book at the latest" value={f.notice_minutes} onChange={(v) => set({ notice_minutes: v })} list={NOTICE} name={before} usual={`${span(d.usual.notice_minutes)} before (usual)`} /><Pick label="Book at the earliest" value={f.days_ahead} onChange={(v) => set({ days_ahead: v })} list={AHEAD} name={(n) => `${n} days ahead`} usual={`${d.usual.days_ahead} days ahead (usual)`} /></div>
      <div className="two"><Field label="Most on one day" optional><input type="number" min={1} max={100} value={f.per_day ?? ""} onChange={(e) => set({ per_day: e.target.value ? Number(e.target.value) : null })} /></Field></div>
      <label className="check"><input type="checkbox" checked={!!f.hours} onChange={(e) => set({ hours: e.target.checked ? d.hours.some((h: any[]) => h.length) ? d.hours : NO_HOURS : null })} /><span>Use other hours than my working hours</span></label>
      {f.hours && <WeekField value={f.hours} onChange={(hours) => set({ hours })} />}</div></details>
    <details className="more"><summary>Approval and changes</summary><div className="form">
      {tick("needs_approval", "I accept each booking myself", "The time is kept until you answer.")}
      {tick("client_moves", "Clients can move to another free time by themselves", "Without this, they ask and you answer.")}
      <div className="two"><Pick label="Clients can change or cancel" value={f.change_minutes} onChange={(v) => set({ change_minutes: v ?? 0 })} list={LIMITS} name={before} /></div></div></details>
    <details className="more"><summary>Link and last page</summary><div className="form">
      <Field label="Name in the link" optional={!start} error={wrong("slug") && "Use small letters, numbers and single dashes, and a name that no other type has."} help={`${host}/${f.slug || "made-from-the-name"}`}><input {...on("slug")} autoCapitalize="none" spellCheck={false} maxLength={60} /></Field>
      {tick("listed", "Show on my booking page", "Without this, only people with its own link can book it.")}
      <Field label="Page to open after booking" optional error={wrong("after_url") && "Use a full address that starts with https://"} help="Such as a thank-you page on your website."><input {...on("after_url")} type="url" inputMode="url" placeholder="https://" /></Field></div></details>
    <ErrorNote error={error} />
    <div className="row"><Button main type="submit" busy={busy} disabled={!f.name.trim() || !f.ways.length}>{start ? "Save changes" : "Add meeting type"}</Button>{start && <span className="small muted">Booked appointments do not change.</span>}</div>
  </form>;
}
