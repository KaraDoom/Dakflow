"use client";
import Link from "next/link";
import { useState } from "react";
import { Captcha } from "@/components/captcha";
import { TimePicker } from "@/components/times";
import { Button, ErrorNote, Field, Note } from "@/components/ui";
import { api, useAction, useKey } from "@/lib/api";
import { length, whenNamed } from "@/lib/format";

export function Booking({ token, d, proposal = "" }: { token: string; d: any; proposal?: string }) {
  const { busy, error, run, clear } = useAction(), [key, renew] = useKey();
  const [service, setService] = useState(d.services.length === 1 ? d.services[0].id : ""), [start, setStart] = useState("");
  const [f, setF] = useState({ client_name: d.proposal?.client_name ?? "", client_email: "", client_phone: "", company: "" });
  const [answer, setAnswer] = useState(""), [round, setRound] = useState(0), [broken, setBroken] = useState(false), [done, setDone] = useState<any>(null);
  const on = (k: keyof typeof f) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const wrong = (k: string) => error?.field === k ? error.message : undefined;
  const about = <div className="stack"><h1 className="big">Book with {d.business.name}</h1>
    <p className="sheet__addr">{[d.business.address, d.business.phone, d.business.email].filter(Boolean).join("\n")}</p>
    {d.proposal && <p>About the proposal “{d.proposal.title}”. Booking a time does not accept it.</p>}</div>;
  if (done) return <div className="stack"><h1 className="big">You are booked</h1><p className="lead">{whenNamed(start, d.timezone)} with {d.business.name}</p>
    {done.late ? <p>A confirmation with a calendar invite will reach {f.client_email} later, maybe tomorrow. Save the link to your appointment page now.</p> : done.emailed ? <p>A confirmation with a calendar invite is on its way to {f.client_email}.</p> : <Note kind="warn"><span>We could not email you a confirmation. Save the link to your appointment page.</span></Note>}
    <div><Link className="btn btn--main" href={`/a/${done.token}`}>Open my appointment</Link></div></div>;
  if (!d.open || !d.services.length) return <div className="stack">{about}<Note kind="warn"><span>Online booking is closed now. Contact {d.business.name} to make an appointment.</span></Note></div>;
  const book = (e: React.FormEvent) => { e.preventDefault(); run(async () => {
    try { setDone(await api("POST", `/public/booking/${token}`, { ...f, proposal: d.proposal ? proposal : "", key, service_id: service, start, captcha: answer })); renew(); }
    catch (x) { setRound(round + 1); throw x; }
  }); };
  return <div className="pair">{about}
    <form className="stack" noValidate onSubmit={book} onChange={() => error && clear()}>
      <fieldset className="field"><legend>What do you want to book?</legend><div className="slots" style={{ gridTemplateColumns: "minmax(0, 1fr)" }}>{d.services.map((s: any) => <label className="slot" key={s.id}><input type="radio" name="service" checked={service === s.id} onChange={() => setService(s.id)} /><span>{s.name}, {length(s.minutes)}</span></label>)}</div></fieldset>
      {service && <TimePicker path={`/public/booking/${token}/times?service_id=${service}`} zone={d.timezone} value={start} onChange={setStart} />}
      {start && <section className="stack" aria-label="Your details"><h2>{whenNamed(start, d.timezone)}</h2>
        <Field label="Your name" error={wrong("client_name")}><input {...on("client_name")} autoComplete="name" /></Field>
        <Field label="Your email" error={wrong("client_email")} help="We send the confirmation and one reminder here."><input {...on("client_email")} type="email" autoComplete="email" /></Field>
        <Field label="Your phone" optional error={wrong("client_phone")}><input {...on("client_phone")} type="tel" autoComplete="tel" /></Field>
        <label className="trap" aria-hidden="true">Company<input {...on("company")} tabIndex={-1} autoComplete="off" /></label>
        {d.captcha_key && (broken ? <Note kind="error"><span>The check that you are a person did not load. Turn off your ad blocker, or contact {d.business.name}.</span></Note> : <Captcha siteKey={d.captcha_key} round={round} onAnswer={setAnswer} onFail={() => setBroken(true)} />)}
        <p className="small muted">{d.business.name} gets these details to manage your appointment. Read our <Link href="/privacy" target="_blank">privacy page</Link>.</p></section>}
      <ErrorNote error={error} />
      {start && <div><Button main type="submit" busy={busy} disabled={!!d.captcha_key && !answer}>Book this time</Button></div>}
    </form></div>;
}
