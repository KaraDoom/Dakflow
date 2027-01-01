"use client";
import Link from "@/components/link";
import { useEffect, useRef, useState } from "react";
import { ProposalPages, ProposalSheet, ProposalSummary } from "@/components/proposal";
import { Button, ErrorNote, Field, Note } from "@/components/ui";
import { api, ApiError, useAction } from "@/lib/api";
import { DEMO, fileUrl } from "@/lib/files";
import { date, dayIn, money } from "@/lib/format";

/** The client's page: read, then accept, book a call or decline. Opening it changes nothing. */
export function ProposalView({ token, start }: { token: string; start: any }) {
  const [d, setD] = useState(start), { busy, error, run, clear } = useAction(), [mode, setMode] = useState("");
  const [f, setF] = useState({ name: "", confirmed: false, reason: "" }), result = useRef<HTMLDivElement>(null), [done, setDone] = useState(false);
  useEffect(() => { if (done) result.current?.focus(); }, [done]);
  const contact = (b: any) => <p className="sheet__addr">{[b.phone, b.email].filter(Boolean).join("\n")}</p>;
  if (d.state === "replaced") return <div className="stack"><h1>This proposal was replaced</h1><p>{d.business.name} sent a newer version. Open the link in the newest email from them.</p>{contact(d.business)}</div>;
  const p = d.sheet, total = money(p.total, p.currency), host = p.business.name, wrong = (k: string) => error?.field === k ? error.message : undefined;
  const reload = async () => { const next = await api("GET", `/public/proposals/${token}`); setD(next); setMode(""); setDone(true); };
  const answer = (e: React.FormEvent) => { e.preventDefault(); run(async () => {
    try { await api("POST", `/public/proposals/${token}`, { answer: mode, ...f }); }
    catch (x) { if (x instanceof ApiError && x.status === 409) await reload().catch(() => {}); throw x; } // answered, replaced or expired meanwhile
    await reload();
  }); };
  const day = d.answered_at && date(dayIn(d.answered_at, p.timezone));
  const call = d.booking && <Link className={`btn${d.state === "accepted" ? " btn--main" : ""}`} href={d.booking}>Book a call</Link>;
  const open = (m: string) => { clear(); setMode(m); };
  return <div className="stack" style={{ gap: "var(--space-xl)" }}>
    <div className="stack">
      <div className="row row--between noprint">
        <p className="muted">{d.state === "sent" ? `Open until ${date(p.expires_on)}` : d.state === "expired" ? "Expired" : `${d.state === "accepted" ? "Accepted" : "Declined"} on ${day}`}</p>
        {DEMO && d.source === "form" ? <button type="button" className="btn" onClick={() => print()}>Print or save as PDF</button> : <a className="btn" href={fileUrl(`/public/proposals/${token}/pdf`)} download>Download PDF</a>}</div>
      {d.source === "pdf" ? <><ProposalSummary main p={p} /><ProposalPages title={p.title} pages={d.pages} src={(n) => fileUrl(`/public/proposals/${token}/pages/${n}`)} /></> : <ProposalSheet main p={p} />}
      {d.can_answer && <div className="reply noprint"><span>{total}</span><a className="btn btn--main" href="#answer">Answer</a></div>}
    </div>
    <section id="answer" className="form noprint" aria-label="Your answer"><div ref={result} tabIndex={-1} className="form reply__in">
      {d.state === "sent" && d.can_answer && <>
        <h2>Your answer</h2>
        {!mode && <><p>{p.business.name} gets your answer at once.{d.booking && " You can also book a call first."}</p>
          <div className="row"><Button main onClick={() => open("accept")}>Accept</Button>{call}<Button onClick={() => open("decline")}>Decline</Button></div></>}
        {mode && <form className="form" noValidate onSubmit={answer} onChange={() => error && clear()}>
          {mode === "accept" ? <>
            <Field label="Your full name" error={wrong("name")}><input name="name" autoFocus autoComplete="name" maxLength={120} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
            <div><label className="check"><input type="checkbox" name="confirmed" aria-invalid={wrong("confirmed") ? true : undefined} checked={f.confirmed} onChange={(e) => setF({ ...f, confirmed: e.target.checked })} /><span>I accept this proposal for {total}.</span></label>
              {wrong("confirmed") && <p className="help help--error" role="alert">{wrong("confirmed")}</p>}</div>
          </> : <Field label="Reason" optional error={wrong("reason")} help={`Only ${host} sees this.`}><textarea name="reason" autoFocus rows={3} maxLength={1000} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} /></Field>}
          {error && !error.field && <ErrorNote error={error} />}
          <div className="row"><Button main type="submit" busy={busy}>{mode === "accept" ? "Accept proposal" : "Decline proposal"}</Button><Button onClick={() => open("")}>Go back</Button></div>
        </form>}
      </>}
      {d.state !== "sent" && !mode && <ErrorNote error={error} />}
      {d.state === "sent" && !d.can_answer && <Note kind="warn"><span>This proposal cannot be answered online now. Contact {host}.</span></Note>}
      {d.state === "accepted" && <><h2>{done ? "Thank you, your answer is saved" : "You accepted this proposal"}</h2>
        <p>{host} knows that you accepted it{done ? "" : ` on ${day}`}.{d.booking && " If you like, book a call to talk about the next step."}</p>{call && <div>{call}</div>}</>}
      {d.state === "declined" && <><h2>{done ? "Your answer is saved" : "You declined this proposal"}</h2><p>Changed your mind? Contact {host}.</p>{contact(p.business)}</>}
      {d.state === "expired" && <><h2>This proposal has expired</h2><p>It can no longer be accepted online. Ask {host} for a new one.</p>{contact(p.business)}</>}
    </div></section>
  </div>;
}
