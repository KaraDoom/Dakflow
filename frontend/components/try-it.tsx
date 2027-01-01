"use client";
import { useState } from "react";

/** Shows a visitor their own business name in a client's inbox. Nothing is sent or saved. */
export function Inbox() {
  const [name, setName] = useState("");
  const shown = name.trim() || "Northlight Studio", address = `hello@${shown.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]/g, "") || "yourbusiness"}.example`;
  return <div className="inbox-try">
    <div className="field"><label htmlFor="try-name">Type your business name</label><input className="input" id="try-name" value={name} maxLength={28} autoComplete="off" placeholder="Northlight Studio" onChange={(e) => setName(e.target.value)} />
      <p className="help">Only a preview. Nothing is sent or saved.</p></div>
    <div className="inbox" aria-live="polite"><p className="inbox__top">Your client’s inbox</p>
      <div className="letter letter--you"><span aria-hidden="true">{[...shown][0].toUpperCase()}</span><p><strong>{shown}</strong><small>{address}</small></p><p className="letter__what">Invoice INV-0042 from {shown}</p></div>
      <div className="letter"><span aria-hidden="true">B</span><p><strong>Billing notification</strong><small>noreply@invoices.some-app.example</small></p><p className="letter__what">You have received a document</p></div></div></div>;
}

const GUESTS = [["Priya Nair", "Yes", 1], ["Tom Becker", "Maybe", 1], ["Elena Cruz", "Yes", 1]] as const;
const ANSWERS = ["Yes", "Maybe", "No"] as const;

/** An invitation that the visitor can answer, next to the list that the business sees. */
export function Party() {
  const [answer, setAnswer] = useState<(typeof ANSWERS)[number] | null>(null);
  const list = [...(answer ? [["You", answer, 1] as const] : []), ...GUESTS], coming = list.reduce((n, [, a, g]) => a === "Yes" ? n + g : n, 0);
  return <div className="party">
    <article className="invite" aria-label="Example invitation"><div className="invite__art" aria-hidden="true"><i /><i /><i /></div>
      <div className="invite__body"><h3>Studio open evening</h3><p>Friday 22 January 2027, 6:30 pm<br />Northlight Studio</p>
        <div className="invite__ask" role="group" aria-label="Will you come?">{ANSWERS.map((a) => <button key={a} type="button" aria-pressed={answer === a} onClick={() => setAnswer(a)}>{a}</button>)}</div></div></article>
    <div className="guests" aria-live="polite"><p className="guests__n"><strong key={coming}>{coming}</strong> coming</p>
      <ul>{list.map(([n, a]) => <li key={n}><span>{n}</span><span className={`status status--${a === "Yes" ? "good" : a === "No" ? "bad" : "warn"}`}>{a}</span></li>)}</ul>
      {!answer && <p className="small">Answer the invitation and watch this list.</p>}</div></div>;
}
