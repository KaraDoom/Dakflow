"use client";
import { useState } from "react";
import { type Answers, Ask } from "@/components/questions";
import { Button, ErrorNote, Field, Note } from "@/components/ui";
import { api, useAction } from "@/lib/api";
import { fileUrl } from "@/lib/files";

const ANSWERS = [["yes", "Yes, I will come"], ["maybe", "Maybe"], ["no", "No, I cannot"]], BASIC = ["name", "contact", "guests"];
const linked = (line: string) => line.split(/(https:\/\/\S+)/).map((x, n) => n % 2 ? <a key={n} href={x} target="_blank" rel="noreferrer nofollow">{x}</a> : x);

export function Rsvp({ token, d }: { token: string; d: any }) {
  const { busy, error, run, clear } = useAction(), [done, setDone] = useState<any>(null), host = d.host;
  const [f, setF] = useState({ answer: "", name: "", contact: "", guests: "1", company: "" }), [answers, setAnswers] = useState<Answers>({});
  const on = (k: keyof typeof f) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const wrong = (k: string) => error?.field === k || (k === "contact" && error && !error.field && error.status === 422) ? error.message : undefined;
  if (done) return <section className="stack"><h2>{f.answer === "no" ? "Thank you for telling us" : done.waiting ? "You are on the waiting list" : "Your reply is saved"}</h2>
    {done.waiting ? <p>The event is full now. {host} will contact you if a place becomes free.</p> : <p>{host} can see your answer. To change it, reply again with the same phone or email.</p>}
    {done.join.length > 0 && <Note><span className="lines">{done.join.map((x: string, n: number) => <span key={n}>{n > 0 && "\n"}{linked(x)}</span>)}</span></Note>}
    <div className="row">{f.answer !== "no" && !done.waiting && <a className="btn btn--main" href={fileUrl(`/public/invitations/${token}/event.ics`)}>Add to calendar</a>}<Button onClick={() => setDone(null)}>Change my reply</Button></div></section>;
  return <form className="form" noValidate onChange={() => error && clear()} onSubmit={(e) => { e.preventDefault(); run(async () => { setDone(await api("POST", `/public/invitations/${token}/rsvp`, { ...f, answers, guests: Number(f.guests) || 0 })); }); }}>
    {d.full && <Note kind="warn"><span>{d.waiting_list ? "This event is full. Say yes to go on the waiting list." : "This event is full. You can still change a reply that you gave before."}</span></Note>}
    <fieldset className="field"><legend><h2>Will you come?</h2></legend><div className="slots slots--wide">{ANSWERS.map(([v, t]) => <label key={v} className="slot"><input type="radio" name="answer" value={v} checked={f.answer === v} onChange={on("answer").onChange} /><span>{t}</span></label>)}</div></fieldset>
    {f.answer && <>
      <Field label="Your name" error={wrong("name")}><input {...on("name")} autoComplete="name" /></Field>
      <Field label="Phone or email" error={wrong("contact")} help={`Only ${host} sees this. With an email address, you hear about changes.`}><input {...on("contact")} autoCapitalize="none" autoComplete="email" /></Field>
      {f.answer !== "no" && <><Field label="How many people, with you?" error={wrong("guests")}><input {...on("guests")} inputMode="numeric" /></Field><Ask questions={d.questions} value={answers} onChange={setAnswers} error={error} /></>}
      <label className="trap" aria-hidden="true">Company<input {...on("company")} tabIndex={-1} autoComplete="off" /></label>
      {error && !BASIC.includes(error.field ?? "") && !error.field?.startsWith("answers.") && error.status !== 422 && <ErrorNote error={error} />}
      <div><Button main type="submit" busy={busy}>Send reply</Button></div></>}
  </form>;
}
