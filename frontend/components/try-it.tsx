"use client";
import { useState } from "react";

/** Shows a visitor their own business name in a client's inbox. Nothing is sent or saved. */
export function Inbox() {
  const [name, setName] = useState("");
  const shown = name.trim() || "Your business";
  return <div className="inbox-try">
    <div className="field"><label htmlFor="try-name">Type your business name</label><input className="input" id="try-name" value={name} maxLength={28} autoComplete="off" onChange={(e) => setName(e.target.value)} />
      <p className="help">Only a preview. Nothing is sent or saved.</p></div>
    <div className="inbox" aria-live="polite"><p className="inbox__top">Your client’s inbox</p>
      <div className="letter letter--you"><span aria-hidden="true">{[...shown][0].toUpperCase()}</span><p><strong>{shown}</strong><small>Your own email address</small></p><p className="letter__what">Invoice from {shown}</p></div>
      <div className="letter"><span aria-hidden="true">?</span><p><strong>Some other app</strong><small>An address your client does not know</small></p><p className="letter__what">You have received a document</p></div></div></div>;
}

const ANSWERS = ["Yes", "Maybe", "No"] as const;

/** An invitation that the visitor can answer, next to the list that the business sees. */
export function Party() {
  const [answer, setAnswer] = useState<(typeof ANSWERS)[number] | null>(null);
  const coming = answer === "Yes" ? 1 : 0;
  return <div className="party">
    <article className="invite" aria-label="What an invitation shows"><div className="invite__art" aria-hidden="true"><i /><i /><i /></div>
      <div className="invite__body"><h3>Your event</h3><p>Your date and time<br />Your place</p>
        <div className="invite__ask" role="group" aria-label="Will you come?">{ANSWERS.map((a) => <button key={a} type="button" aria-pressed={answer === a} onClick={() => setAnswer(a)}>{a}</button>)}</div></div></article>
    <div className="guests" aria-live="polite"><p className="guests__n"><strong key={coming}>{coming}</strong> coming</p>
      {answer ? <ul><li><span>You</span><span className={`status status--${answer === "Yes" ? "good" : answer === "No" ? "bad" : "warn"}`}>{answer}</span></li></ul>
        : <p>No replies yet. Answer the invitation, and you are the first on the list.</p>}</div></div>;
}
