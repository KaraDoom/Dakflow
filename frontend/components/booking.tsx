"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { brand } from "@/components/brand";
import { Captcha } from "@/components/captcha";
import { MonthPicker } from "@/components/month";
import { type Answers, Ask } from "@/components/questions";
import { isRemote, wayName, wayNote, WAYS } from "@/components/ways";
import { Button, ErrorNote, Field, Note } from "@/components/ui";
import { ZoneField } from "@/components/zone";
import { api, useAction, useKey } from "@/lib/api";
import { fileUrl } from "@/lib/files";
import { length, longDay, money, myZone, time, whenNamed, zoneLabel } from "@/lib/format";

const cost = (s: any) => s.price && money(s.price, s.currency).replace(/\.00$/, "");

/** The booking page of a business: its meeting types, or one of them with its calendar. `inside` is the copy that other websites show. */
export function Booking({ d, zones, type, proposal = "", inside }: { d: any; zones: string[]; type: string; proposal?: string; inside?: boolean }) {
  const base = inside ? "/embed" : "/book", query = proposal && `?proposal=${encodeURIComponent(proposal)}`;
  const only = d.services.length === 1 ? d.services[0] : null, title = d.title || `Book with ${d.business.name}`;
  const closed = (!d.open || !d.services.length) && <Note kind="warn"><span>Online booking is closed now. Contact {d.business.name} to make an appointment.</span></Note>;
  const face = <>{d.has_logo && <img className="host__logo" src={fileUrl(`/public/booking/${d.slug}/logo`)} alt="" />}
    {d.has_photo && <img className="host__photo" src={fileUrl(`/public/booking/${d.slug}/photo`)} alt="" width="72" height="72" />}</>;
  const contact = (address = true) => <p className="sheet__addr">{[address && d.business.address, d.business.phone, d.business.email].filter(Boolean).join("\n")}</p>;
  const about = d.proposal && <p>About the proposal “{d.proposal.title}”. Booking a time does not accept it.</p>;
  return <div className="branded" style={brand(d.color)}>{closed || !only
    ? <div className="stack types"><header className="host">{face}<h1 className="big">{title}</h1>{d.intro && <p className="lead lines">{d.intro}</p>}{about}</header>
      {closed || <ul className="type-list">{d.services.map((s: any) => <li key={s.id}><Link className="type" href={`${base}/${d.slug}/${s.slug}${query}`}>
        <span className="type__name">{s.name}</span>{s.description && <span className="type__text">{s.description}</span>}
        <span className="type__facts"><span>{length(s.minutes)}</span><span>{s.ways.map((w: any) => wayName(w.kind)).join(" or ").replace(/ or ./g, (x: string) => x.toLowerCase())}</span>{s.price && <span>{cost(s)}</span>}</span></Link></li>)}</ul>}
      {contact()}</div>
    : <One d={d} s={only} zones={zones} proposal={proposal} inside={inside} back={type && d.listed > 1 ? `${base}/${d.slug}${query}` : ""} title={title} face={face} about={about} contact={contact} />}</div>;
}

function One({ d, s, zones, proposal, inside, back, title, face, about, contact }: any) {
  const { busy, error, run, clear } = useAction(), [key, renew] = useKey();
  const [kind, setKind] = useState(s.ways[0].kind), [mine, setMine] = useState(d.timezone), [start, setStart] = useState(""), [filling, fill] = useState(false);
  const [f, setF] = useState({ client_name: d.proposal?.client_name ?? "", client_email: "", client_phone: "", address: "", company: "" }), [answers, setAnswers] = useState<Answers>({});
  const [answer, setAnswer] = useState(""), [round, setRound] = useState(0), [broken, setBroken] = useState(false), [done, setDone] = useState<any>(null);
  useEffect(() => { const z = myZone(); setMine(z === "Asia/Calcutta" ? "Asia/Kolkata" : z); }, []);
  const way = s.ways.find((w: any) => w.kind === kind), remote = isRemote(way), zone = remote ? mine : d.timezone, name = d.business.name;
  const calls = way.kind === "phone" && way.caller !== "client", out = inside ? { target: "_blank", rel: "noreferrer" } : {};
  const on = (k: keyof typeof f) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const wrong = (k: string) => error?.field === k ? error.message : undefined;
  useEffect(() => {
    // Stay when the link to the appointment was not emailed, because it is only here.
    if (!done?.next || inside || !done.emailed) return;
    const t = setTimeout(() => location.assign(done.next), 5000);
    return () => clearTimeout(t);
  }, [done]);
  const details = useRef<HTMLElement>(null);
  useEffect(() => { if (filling) details.current?.scrollIntoView({ block: "start" }); }, [filling]);
  if (done) return <div className="stack done"><h1 className="big">{done.pending ? "Your request is sent" : "You are booked"}</h1><p className="lead">{s.name} with {name}<br />{whenNamed(start, zone)}</p>
    {done.pending && <p>{name} must say yes first. The time is kept for you, and you get an email with the answer.</p>}
    {!done.emailed ? <Note kind="warn"><span>We could not email you. Save the link to your appointment page.</span></Note>
      : done.late ? <p>An email will reach {f.client_email} later, maybe tomorrow. Save the link to your appointment page now.</p>
      : !done.pending && <p>A confirmation with a calendar invite is on its way to {f.client_email}.</p>}
    <div className="row"><a className="btn btn--main" href={`/a/${done.token}`} {...out}>Open my appointment</a>{done.next && <a className="btn" href={done.next} target={inside ? "_top" : undefined} rel="noreferrer">Continue</a>}</div></div>;
  const book = (e: React.FormEvent) => { e.preventDefault(); run(async () => {
    try { setDone(await api("POST", `/public/booking/${d.slug}`, { ...f, answers, zone: mine, way: kind, proposal: d.proposal ? proposal : "", key, service_id: s.id, start, captcha: answer })); renew(); scrollTo({ top: 0 }); }
    catch (x: any) { setRound(round + 1); if (x.status === 409) { fill(false); } throw x; }
  }); };
  return <div className="book">
    <aside className="book__about"><header className="host">{back && <p className="small"><Link href={back}>All meetings</Link></p>}{face}<p className="muted">{title}</p><h1 className="book__name">{s.name}</h1></header>
      <dl className="bits"><div><dt>Length</dt><dd>{length(s.minutes)}</dd></div><div><dt>Where</dt><dd>{s.ways.length > 1 && !filling ? s.ways.map((w: any) => wayName(w.kind)).join(" or ") : <>{wayName(kind)}<span className="sub lines">{wayNote(way, d.business)}</span></>}</dd></div>
        {s.price && <div><dt>Price</dt><dd>{cost(s)}</dd></div>}
        {start && <div><dt>Time</dt><dd>{longDay(start, zone)}<br />{time(start, zone)} ({zoneLabel(zone, start)})</dd></div>}</dl>
      {s.description && <p className="lines">{s.description}</p>}{d.intro && !back && <p className="lines">{d.intro}</p>}{about}{contact(!s.ways.some((w: any) => w.kind === "in_person"))}</aside>
    <form className="stack" noValidate onSubmit={book} onChange={() => error && clear()}>
      <div className="stack" hidden={filling}>
        {s.ways.length > 1 && <fieldset className="field"><legend>How do you want to meet?</legend><div className="slots slots--wide">{s.ways.map((w: any) => { const Icon = WAYS[w.kind].icon;
          return <label className="slot" key={w.kind}><input type="radio" name="way" checked={kind === w.kind} onChange={() => setKind(w.kind)} /><span><Icon size={18} aria-hidden />{wayName(w.kind)}</span></label>; })}</div></fieldset>}
        <h2>Choose a day and time</h2>
        <MonthPicker path={`/public/booking/${d.slug}/times?service_id=${s.id}`} zone={zone} ahead={s.days_ahead} value={start} onChange={setStart} />
        {remote ? <ZoneField names={zones} value={mine} onChange={setMine} /> : <p className="small muted">Times are in {zoneLabel(d.timezone)}, where you meet.</p>}
        {error?.status === 409 && !filling && <ErrorNote error={error} />}
        {start && <div className="book__next"><Button main onClick={() => { fill(true); }}>Continue with {time(start, zone)}</Button></div>}
      </div>
      {filling && <section ref={details} className="stack" aria-label="Your details"><div className="row row--between"><h2>Your details</h2><Button onClick={() => fill(false)}>Change time</Button></div>
        <Field label="Your name" error={wrong("client_name")}><input {...on("client_name")} autoComplete="name" /></Field>
        <Field label="Your email" error={wrong("client_email")} help={s.needs_approval ? "The answer comes here." : "The confirmation comes here."}><input {...on("client_email")} type="email" autoComplete="email" /></Field>
        <Field label="Your phone" optional={!calls} error={wrong("client_phone")} help={calls ? `${name} calls you on this number. Add the country code if you are in another country.` : undefined}><input {...on("client_phone")} type="tel" autoComplete="tel" /></Field>
        {kind === "client_place" && <Field label="Your address" error={wrong("address")}><textarea {...on("address")} rows={2} maxLength={300} autoComplete="street-address" /></Field>}
        <Ask questions={s.questions} value={answers} onChange={setAnswers} error={error} />
        <label className="trap" aria-hidden="true">Company<input {...on("company")} tabIndex={-1} autoComplete="off" /></label>
        {d.captcha_key && (broken ? <Note kind="error"><span>The check that you are a person did not load. Turn off your ad blocker, or contact {name}.</span></Note> : <Captcha siteKey={d.captcha_key} round={round} onAnswer={setAnswer} onFail={() => setBroken(true)} />)}
        <p className="small muted">{name} gets these details to manage your appointment. Read our <Link href="/privacy" target="_blank">privacy page</Link>.</p>
        <ErrorNote error={error} />
        <div><Button main type="submit" busy={busy} disabled={!!d.captcha_key && !answer}>{s.needs_approval ? "Ask for this time" : "Book this time"}</Button></div></section>}
    </form></div>;
}
