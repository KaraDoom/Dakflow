import { longDay, time, zoneLabel } from "@/lib/format";

export type CardData = { title: string; starts_at: string; timezone: string; place: string; message: string; host?: string; image?: string | null };

/** The invitation, the same in the editor and on the guest's page. */
export function InvitationCard({ card: c }: { card: CardData }) {
  const ok = c.starts_at && !Number.isNaN(Date.parse(c.starts_at));
  return <article className="card" aria-label="Invitation">
    {c.image && <img className="card__img" src={c.image} alt="" />}
    <div className="card__in">
      {c.host && <p className="muted">{c.host} invites you to</p>}
      <h1 className="card__title">{c.title || "Your title"}</h1>
      <p className="card__when">{ok ? <>{longDay(c.starts_at, c.timezone)}<br />{time(c.starts_at, c.timezone)} ({zoneLabel(c.timezone, c.starts_at)})</> : "Date and time"}</p>
      <p className="card__place">{c.place || "Place"}</p>
      {c.message && <p className="card__msg">{c.message}</p>}
    </div>
  </article>;
}
