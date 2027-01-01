/** How a bulk email looks to the person who gets it. */
export function MailingCard({ m }: { m: { subject: string; message: string; business?: string; contact?: string; address?: string } }) {
  return <article className="card" aria-label="The email"><div className="card__in">
    <p className="muted">{m.business}</p>
    <h2>{m.subject || "Your subject"}</h2>
    <p className="card__msg">{m.message || "Your message"}</p>
    <p className="small muted wrap">Questions? Contact {m.business} at {m.contact}. {m.address}</p>
    <p className="small muted"><u>Stop emails from {m.business}</u></p>
  </div></article>;
}
