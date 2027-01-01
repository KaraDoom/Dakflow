import { Status } from "@/components/ui";
import { SheetData, SheetItems } from "@/components/sheet";
import { date, money, openUntil } from "@/lib/format";

export type ProposalData = Pick<SheetData, "items" | "total" | "currency" | "tax" | "business" | "client"> & { template: string; title: string; intro: string; terms: string; version: number; date: string; expires_on: string; timezone: string };

export const TEMPLATES = [["simple", "Simple"], ["letter", "Letter"], ["bold", "Bold"]];

/** "Accepted" for an email means something else, so an accepted proposal has its own word in the list. */
export const ProposalStatus = ({ of }: { of: string }) => <Status of={of === "accepted" ? "agreed" : of} />;

/** A proposal made in Clivoy: the same in the editor, on the client's page and in the PDF. */
export function ProposalSheet({ p, main }: { p: ProposalData; main?: boolean }) {
  const t = p.tax, Title = main ? "h1" : "p", ids = (id?: string) => id ? `${t!.id_label}: ${id}` : "";
  const contact = <p className="sheet__addr">{[p.business.address, p.business.phone, p.business.email, t && ids(t.seller_id)].filter(Boolean).join("\n")}</p>;
  const title = <Title className="offer__title">{p.title || "Your title"}</Title>;
  return <div className="sheet-box"><article className={`sheet offer offer--${p.template}`} aria-label={p.title || "Proposal"}>
    <div className="offer__top">
      <div>{p.business.logo && <img className="sheet__logo" src={p.business.logo} alt="" />}<p className="sheet__name">{p.business.name}</p>{p.template !== "simple" && contact}</div>
      {p.template === "simple" && contact}
      {p.template === "bold" && title}
    </div>
    {p.template !== "bold" && title}
    <dl className="facts">
      <div><dt>Prepared for</dt><dd>{p.client.name || "Your client"}</dd><dd className="sheet__addr">{[p.client.address, t && ids(t.client_id)].filter(Boolean).join("\n")}</dd></div>
      <div><dt>Date</dt><dd>{date(p.date)}</dd></div>
      <div><dt>Open until</dt><dd>{openUntil(p.expires_on, p.timezone)}</dd></div>
      {p.version > 1 && <div><dt>Version</dt><dd>{p.version}</dd></div>}
    </dl>
    {p.intro && <p className="offer__text">{p.intro}</p>}
    <SheetItems of={p} />
    {p.terms && <section className="stack stack--tight"><h2>Terms</h2><p className="offer__text">{p.terms}</p></section>}
  </article></div>;
}

/** An uploaded PDF as pictures of its pages. */
export function ProposalPages({ title, pages, src }: { title: string; pages: { width: number; height: number }[]; src: (page: number) => string }) {
  return <div className="papers">{pages.map((x, n) => <img key={n} src={src(n + 1)} width={x.width} height={x.height} loading={n ? "lazy" : undefined} alt={`${title}, page ${n + 1} of ${pages.length}`} />)}</div>;
}

/** What an uploaded PDF cannot say for itself: who it is for, the total and the last day. */
export function ProposalSummary({ p, main }: { p: ProposalData; main?: boolean }) {
  const Title = main ? "h1" : "h2";
  return <div className="stack"><p className="muted">{p.business.name}</p><Title className="offer__title">{p.title}</Title>
    <dl className="facts"><div><dt>Prepared for</dt><dd>{p.client.name}</dd></div><div><dt>Total</dt><dd>{money(p.total, p.currency)}</dd></div><div><dt>Open until</dt><dd>{openUntil(p.expires_on, p.timezone)}</dd></div>
      {p.version > 1 && <div><dt>Version</dt><dd>{p.version}</dd></div>}</dl></div>;
}
