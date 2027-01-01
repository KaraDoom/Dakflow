"use client";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { InvitationCard } from "@/components/card";
import { Button, ErrorNote, Field } from "@/components/ui";
import { api, useAction, useApi, useKey } from "@/lib/api";
import { fileUrl } from "@/lib/files";
import { clockIn, dayIn, HOME, moment, zoneLabel } from "@/lib/format";

export function InvitationForm({ start }: { start?: any }) {
  const router = useRouter(), me = useApi("/settings"), { busy, error, run, clear } = useAction(), [key] = useKey();
  const [id, setId] = useState<string | undefined>(start?.id), [file, setFile] = useState<File | null>(null), [drop, setDrop] = useState(false), [local, setLocal] = useState("");
  const zone = start?.timezone ?? me.data?.timezone ?? HOME;
  const [f, setF] = useState({ title: start?.title ?? "", day: start ? dayIn(start.starts_at, start.timezone) : "", clock: start ? clockIn(start.starts_at, start.timezone) : "", place: start?.place ?? "", message: start?.message ?? "" });
  useEffect(() => {
    if (!file) return setLocal("");
    const reader = new FileReader();
    reader.onload = () => setLocal(String(reader.result));
    reader.readAsDataURL(file);
  }, [file]);
  const on = (k: keyof typeof f) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const wrong = (k: string) => error?.field?.endsWith(k) ? error.message : undefined;
  const saved = start?.has_image && !drop ? fileUrl(`/invitations/${start.id}/image`) : null;
  const starts_at = f.day && f.clock ? `${f.day}T${f.clock}` : "", at = starts_at && moment(f.day, f.clock, zone);
  const save = (e: React.FormEvent) => { e.preventDefault(); run(async () => {
    const invitation = { title: f.title, place: f.place, message: f.message, starts_at };
    let made = id;
    if (made) await api("PUT", `/invitations/${made}`, invitation);
    else { made = (await api("POST", "/invitations", { key, invitation })).id as string; setId(made); }
    if (file) { const form = new FormData(); form.append("file", file); await api("POST", `/invitations/${made}/image`, form); }
    else if (drop) await api("DELETE", `/invitations/${made}/image`);
    router.push(`/app/invitations/${made}`);
  }); };
  return <div className="pair">
    <form className="form" noValidate onSubmit={save} onChange={() => error && clear()}>
      <Field label="Title" error={wrong("title")}><input {...on("title")} maxLength={120} autoComplete="off" /></Field>
      <div className="two"><Field label="Date" error={wrong("starts_at")}><input {...on("day")} type="date" /></Field><Field label="Start time" help={zoneLabel(zone, at)}><input {...on("clock")} type="time" /></Field></div>
      <Field label="Place" error={wrong("place")}><textarea {...on("place")} rows={2} maxLength={300} /></Field>
      <Field label="Message" optional error={wrong("message")}><textarea {...on("message")} rows={4} maxLength={2000} /></Field>
      <Field label="Picture" optional help="PNG, JPG or WebP, smaller than 2 MB."><input type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></Field>
      {saved && !file && <div><Button onClick={() => setDrop(true)}>Remove picture</Button></div>}
      <ErrorNote error={error} />
      <div className="row"><Button main type="submit" busy={busy} disabled={!starts_at}>{start ? "Save changes" : "Create invitation"}</Button><span className="small muted">Nothing is sent yet.</span></div>
    </form>
    <section className="stack" aria-label="Preview"><p className="label">Your guests see this</p><InvitationCard card={{ ...f, starts_at: at, timezone: zone, host: me.data?.name, image: local || saved }} /></section>
  </div>;
}
