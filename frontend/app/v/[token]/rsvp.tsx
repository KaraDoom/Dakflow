"use client";
import { useState } from "react";
import { Button, ErrorNote, Field } from "@/components/ui";
import { api, useAction } from "@/lib/api";

const ANSWERS = [["yes", "Yes, I will come"], ["maybe", "Maybe"], ["no", "No, I cannot"]];

export function Rsvp({ token, host }: { token: string; host: string }) {
  const { busy, error, run, clear } = useAction(), [done, setDone] = useState(false);
  const [f, setF] = useState({ answer: "", name: "", contact: "", guests: "1", company: "" });
  const on = (k: keyof typeof f) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const wrong = (k: string) => error?.field === k || (k === "contact" && error && !error.field && error.status === 422) ? error.message : undefined;
  if (done) return <section className="stack"><h2>{f.answer === "no" ? "Thank you for telling us" : "Your reply is saved"}</h2><p>{host} can see your answer. To change it, reply again with the same phone or email.</p><div><Button onClick={() => setDone(false)}>Change my reply</Button></div></section>;
  return <form className="form" noValidate onChange={() => error && clear()} onSubmit={(e) => { e.preventDefault(); run(async () => { await api("POST", `/public/invitations/${token}/rsvp`, { ...f, guests: Number(f.guests) || 0 }); setDone(true); }); }}>
    <fieldset className="field"><legend><h2>Will you come?</h2></legend><div className="slots" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))" }}>{ANSWERS.map(([v, t]) => <label key={v} className="slot"><input type="radio" name="answer" value={v} checked={f.answer === v} onChange={on("answer").onChange} /><span>{t}</span></label>)}</div></fieldset>
    {f.answer && <>
      <Field label="Your name" error={wrong("name")}><input {...on("name")} autoComplete="name" /></Field>
      <Field label="Phone or email" error={wrong("contact")} help={`Only ${host} sees this.`}><input {...on("contact")} autoCapitalize="none" autoComplete="email" /></Field>
      {f.answer !== "no" && <Field label="How many people, with you?" error={wrong("guests")}><input {...on("guests")} inputMode="numeric" /></Field>}
      <label className="trap" aria-hidden="true">Company<input {...on("company")} tabIndex={-1} autoComplete="off" /></label>
      {error && !["name", "contact", "guests"].includes(error.field ?? "") && error.status !== 422 && <ErrorNote error={error} />}
      <div><Button main type="submit" busy={busy}>Send reply</Button></div></>}
  </form>;
}
