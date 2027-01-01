import Link from "@/components/link";
import { Film } from "@/components/film";
import { Prices } from "@/components/prices";
import { Inbox, Party } from "@/components/try-it";
import { fromApi } from "@/lib/server";
import "./home.css";

const LOG = [["Invoice INV-0042", "maya@cole.example", "Accepted by server", "good"], ["Reminder, Tuesday 11:30 am", "maya@cole.example", "Accepted by server", "good"],
  ["Proposal, garden design", "sam@oldaddress.example", "Bounced, so we stop emailing it", "bad"], ["Invitation, open evening", "lee@example.org", "Unclear, so we ask you first", "warn"]];
const START = [["Apply", "Tell us about your business. It takes a few minutes."], ["We call you", "We answer your questions and confirm the plan."],
  ["Pay directly", "We send you the payment details. Nothing renews by itself."], ["Connect your email", "Do it yourself, or ask us to set it up."]];

export default async function Home() {
  const site = await fromApi("/public/site");
  return <main className="home">
    <Film />
    <section className="band"><div className="container pair"><div className="pair__say"><h2>It comes from you, not from an app</h2>
      <p>Clivoy sends through your own email account. Your clients see your name and your address, and their replies come to you.</p></div><Inbox /></div></section>
    <section className="band band--dark"><div className="container pair pair--flip"><div className="pair__say"><h2>Invite people, and see who is coming</h2>
      <p>Send one link with your picture, date and place. Guests reply yes, no or maybe, and you see the list. Go on, answer this one.</p></div><Party /></div></section>
    <section className="band"><div className="container"><div className="wide-say"><h2>You see what really happened to every email</h2>
      <p>Clivoy shows the real answer from your email provider. If an address bounces, it stops emailing it. If a result is unclear, it asks you and never sends twice.</p></div>
      <ul className="log">{LOG.map(([what, to, word, kind]) => <li key={what}><strong>{what}</strong><span className="fig">{to}</span><span className={`log__is log__is--${kind}`}>{word}</span></li>)}</ul>
      <p className="muted small log__note">Sample emails. Your email password is stored encrypted and never shown again.</p></div></section>
    <section className="band band--coral"><div className="container"><h2>Start in four steps</h2>
      <ol className="start">{START.map(([t, p]) => <li key={t}><h3>{t}</h3><p>{p}</p></li>)}</ol></div></section>
    <section className="band" id="pricing"><div className="container"><Prices plans={site.plans} /></div></section>
    <section className="last"><div className="container"><h2>Send the next one from you</h2><Link className="btn btn--big" href="/apply">Apply for an account</Link></div><p className="last__name" aria-hidden="true">Clivoy</p></section>
  </main>;
}
