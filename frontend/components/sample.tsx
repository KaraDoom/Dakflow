"use client";
import { Booking } from "@/app/b/[token]/booking";
import { InvoiceView } from "@/app/i/[token]/view";
import { ProposalView } from "@/app/p/[token]/view";
import { InvitationView } from "@/app/v/[token]/view";
import { Manage } from "@/app/a/[token]/manage";
import { Gone, PublicFrame } from "@/components/public";
import { Load } from "@/components/ui";
import { useApi } from "@/lib/api";

const PAGES = { p: ["proposals", "proposal"], i: ["invoices", "invoice"], a: ["appointments", "appointment"], v: ["invitations", "invitation"], b: ["booking", "booking page"] } as const;

/** The client's pages in the sample version. Its data lives in this browser, so the server cannot draw them. */
export function SamplePage({ kind, token, query = "" }: { kind: keyof typeof PAGES; token: string; query?: string }) {
  const [path, what] = PAGES[kind], from = useApi(`/public/${path}/${token}${query}`);
  if (from.error) return <Gone what={what} />;
  return <PublicFrame wide={kind === "b"} page={from.data ? `${location.origin}/${kind}/${token}` : ""}><Load from={from}>{(d) =>
    kind === "p" ? <ProposalView token={token} start={d} /> : kind === "i" ? <InvoiceView token={token} inv={d} /> : kind === "a" ? <Manage token={token} start={d} />
      : kind === "v" ? <InvitationView token={token} d={d} /> : <Booking token={token} d={d} proposal={decodeURIComponent(query.split("=")[1] ?? "")} />}</Load></PublicFrame>;
}
