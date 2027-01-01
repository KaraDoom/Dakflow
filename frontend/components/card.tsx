import { brand } from "@/components/brand";
import { dayIn, longDay, time, zoneLabel } from "@/lib/format";

export type CardData = { title: string; starts_at: string; ends_at?: string | null; timezone: string; place: string; message: string; host?: string; image?: string | null; mode?: string; color?: string; layout?: string; reply_by?: string | null };
/** Where an online event takes place. The link itself comes after the reply. */
export const modeText = (mode?: string) => mode === "video" ? "Online, by video" : mode === "phone" ? "By phone" : "";

/** The invitation, the same in the editor and on the guest's page. */
export function InvitationCard({ card: c }: { card: CardData }) {
  const good = (v?: string | null) => !!v && !Number.isNaN(Date.parse(v)), layout = c.layout || "classic", z = c.timezone, end = good(c.ends_at) ? c.ends_at! : "";
  const host = c.host && <p className="muted">{c.host} invites you to</p>, title = <h1 className="card__title">{c.title || "Your title"}</h1>;
  const image = c.image && <img className="card__img" src={c.image} alt="" />;
  const when = <p className="card__when">{!good(c.starts_at) ? "Date and time" : end && dayIn(end, z) !== dayIn(c.starts_at, z)
    ? <>{longDay(c.starts_at, z)}, {time(c.starts_at, z)}<br />to {longDay(end, z)}, {time(end, z)} ({zoneLabel(z, c.starts_at)})</>
    : <>{longDay(c.starts_at, z)}<br />{time(c.starts_at, z)}{end && ` to ${time(end, z)}`} ({zoneLabel(z, c.starts_at)})</>}</p>;
  const online = modeText(c.mode), rest = <>{when}
    {online ? <p className="card__place">{online}{c.place && `\n${c.place}`}</p> : <p className="card__place">{c.place || "Place"}{c.mode === "both" && "\nYou can also join online"}</p>}
    {c.message && <p className="card__msg">{c.message}</p>}
    {good(c.reply_by) && <p>Please reply by {longDay(c.reply_by!, z)}.</p>}</>;
  return <div className={c.color ? "branded" : undefined} style={brand(c.color)}><article className={`card card--${layout}`} aria-label="Invitation">
    {layout === "bold" ? <><div className="card__top">{host}{title}</div>{image}<div className="card__in">{rest}</div></>
      : layout === "side" ? <div className="card__two">{image}<div className="card__in">{host}{title}{rest}</div></div>
      : <>{image}<div className="card__in">{host}{title}{rest}</div></>}
  </article></div>;
}
