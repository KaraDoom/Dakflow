"use client";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ColorField } from "@/components/brand";
import { InvitationCard } from "@/components/card";
import { type Question, QuestionsEditor, readyQuestions } from "@/components/questions";
import { RemindersField } from "@/components/reminders";
import { AccountField, useAccounts } from "@/components/send";
import { Button, ErrorNote, Field } from "@/components/ui";
import { api, useAction, useApi, useKey } from "@/lib/api";
import { fileUrl } from "@/lib/files";
import { clockIn, dayIn, HOME, moment, zoneLabel } from "@/lib/format";

const MODES = [["in_person", "At a place"], ["video", "Online, by video"], ["both", "At a place and online"], ["phone", "By phone"]], LAYOUTS = [["classic", "Classic"], ["side", "Side by side"], ["bold", "Bold"]];

export function InvitationForm({ start }: { start?: any }) {
  const router = useRouter(), me = useApi("/settings"), { busy, error, run, clear } = useAction(), [key] = useKey(), accounts = useAccounts(start?.remind_from ?? "");
  const [id, setId] = useState<string | undefined>(start?.id), [file, setFile] = useState<File | null>(null), [drop, setDrop] = useState(false), [local, setLocal] = useState("");
  const zone = start?.timezone ?? me.data?.timezone ?? HOME, day = (v?: string) => v ? dayIn(v, start.timezone) : "", clock = (v?: string) => v ? clockIn(v, start.timezone) : "";
  const [f, setF] = useState({ title: start?.title ?? "", day: day(start?.starts_at), clock: clock(start?.starts_at), endDay: day(start?.ends_at), endClock: clock(start?.ends_at), mode: start?.mode ?? "in_person", place: start?.place ?? "", link: start?.link ?? "", phone: start?.phone ?? "", message: start?.message ?? "",
    replyDay: day(start?.reply_by), capacity: start?.capacity ? String(start.capacity) : "", waiting_list: start?.waiting_list ?? false, questions: (start?.questions ?? []) as Question[], color: start?.color ?? "", layout: start?.layout ?? "classic", reminders: (start?.reminders ?? []) as number[] });
  useEffect(() => {
    if (!file) return setLocal("");
    const reader = new FileReader();
    reader.onload = () => setLocal(String(reader.result));
    reader.readAsDataURL(file);
  }, [file]);
  const set = (part: Partial<typeof f>) => { setF((x) => ({ ...x, ...part })); if (error) clear(); };
  const on = (k: keyof typeof f) => ({ name: k, value: f[k] as string, onChange: (e: any) => set({ [k]: e.target.value } as any) });
  const wrong = (k: string) => error?.field?.endsWith(k) ? error.message : undefined;
  const saved = start?.has_image && !drop ? fileUrl(`/invitations/${start.id}/image`) : null, online = f.mode === "video" || f.mode === "both", there = f.mode === "in_person" || f.mode === "both";
  const starts_at = f.day && f.clock ? `${f.day}T${f.clock}` : "", at = starts_at && moment(f.day, f.clock, zone), endDay = f.endDay || f.day, ends_at = f.endClock && endDay ? `${endDay}T${f.endClock}` : null, reply_by = f.replyDay ? `${f.replyDay}T23:59` : null;
  const save = (e: React.FormEvent) => { e.preventDefault(); run(async () => {
    // The end of the last day to reply can be after the start, when it is the day of the event itself.
    const invitation = { title: f.title, starts_at, ends_at, mode: f.mode, place: f.place, link: online ? f.link : "", phone: f.mode === "phone" ? f.phone : "", message: f.message, reply_by: reply_by && reply_by > starts_at ? starts_at : reply_by,
      capacity: Number(f.capacity) || null, waiting_list: !!f.capacity && f.waiting_list, questions: readyQuestions(f.questions), color: f.color, layout: f.layout, reminders: f.reminders, remind_from: f.reminders.length ? accounts.chosen || null : null };
    let made = id;
    if (made) await api("PUT", `/invitations/${made}`, invitation);
    else { made = (await api("POST", "/invitations", { key, invitation })).id as string; setId(made); }
    if (file) { const form = new FormData(); form.append("file", file); await api("POST", `/invitations/${made}/image`, form); }
    else if (drop) await api("DELETE", `/invitations/${made}/image`);
    router.push(`/app/invitations/${made}`);
  }); };
  return <div className="pair">
    <form className="form" noValidate onSubmit={save}>
      <Field label="Title" error={wrong("title")}><input {...on("title")} maxLength={120} autoComplete="off" /></Field>
      <div className="two"><Field label="Date" error={wrong("starts_at")}><input {...on("day")} type="date" /></Field><Field label="Start time" help={zoneLabel(zone, at)}><input {...on("clock")} type="time" /></Field></div>
      <div className="two"><Field label="Ends at" optional error={wrong("ends_at")}><input {...on("endClock")} type="time" /></Field>{f.endClock && <Field label="End date" help="Only if it is another day."><input type="date" min={f.day} value={endDay} onChange={(e) => set({ endDay: e.target.value })} /></Field>}</div>
      <Field label="Where"><select {...on("mode")}>{MODES.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></Field>
      {there && <Field label="Place" error={wrong("place")}><textarea {...on("place")} rows={2} maxLength={300} /></Field>}
      {online && <Field label="Link to the video call" optional error={wrong("link") && "Use a full address that starts with https://"} help="Guests see it only after they reply yes or maybe."><input {...on("link")} type="url" inputMode="url" placeholder="https://" /></Field>}
      {f.mode === "phone" && <Field label="Number to call" optional error={wrong("phone")} help="Guests see it only after they reply yes or maybe."><input {...on("phone")} type="tel" maxLength={30} /></Field>}
      <Field label="Message" optional error={wrong("message")}><textarea {...on("message")} rows={4} maxLength={2000} /></Field>
      <Field label="Picture" optional help="PNG, JPG or WebP, smaller than 2 MB."><input type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></Field>
      {saved && !file && <div><Button onClick={() => setDrop(true)}>Remove picture</Button></div>}
      <details className="more"><summary>Design</summary><div className="form">
        <fieldset className="field"><legend>Layout</legend><div className="chips">{LAYOUTS.map(([v, t]) => <label key={v} className="slot"><input type="radio" name="layout" checked={f.layout === v} onChange={() => set({ layout: v })} /><span>{t}</span></label>)}</div></fieldset>
        <ColorField label="Color" value={f.color} onChange={(color) => set({ color })} /></div></details>
      <details className="more"><summary>Replies and guest limit</summary><div className="form">
        <div className="two"><Field label="Last day to reply" optional error={wrong("reply_by")}><input {...on("replyDay")} type="date" max={f.day} /></Field><Field label="Most people" optional error={wrong("capacity") && "Use a number from 1."} help="All who come, guests of guests too."><input {...on("capacity")} inputMode="numeric" /></Field></div>
        {f.capacity && <label className="check"><input type="checkbox" checked={f.waiting_list} onChange={(e) => set({ waiting_list: e.target.checked })} /><span>Keep a waiting list when it is full<span className="help" style={{ display: "block" }}>You choose who gets a free place.</span></span></label>}
        <QuestionsEditor value={f.questions} onChange={(questions) => set({ questions })} known="Name, contact and number of people are always there. You can add up to 15 more, such as food choices." /></div></details>
      <details className="more"><summary>Reminders</summary><div className="form">
        <RemindersField value={f.reminders} onChange={(reminders) => set({ reminders })} help="They go to everyone you emailed and everyone who replied with an email address, except people who said no. Each one uses 1 email." />
        {f.reminders.length > 0 && <AccountField from={accounts} />}</div></details>
      <ErrorNote error={error} />
      <div className="row"><Button main type="submit" busy={busy} disabled={!starts_at}>{start ? "Save changes" : "Create invitation"}</Button><span className="small muted">Nothing is sent yet.</span></div>
    </form>
    <section className="stack" aria-label="Preview"><p className="label">Your guests see this</p><InvitationCard card={{ ...f, starts_at: at, ends_at: ends_at && moment(endDay, f.endClock, zone), reply_by: f.replyDay && moment(f.replyDay, "12:00", zone), timezone: zone, host: me.data?.name, image: local || saved }} /></section>
  </div>;
}
