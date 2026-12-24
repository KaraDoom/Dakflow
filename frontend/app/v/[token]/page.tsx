import type { Metadata } from "next";
import { InvitationCard } from "@/components/card";
import { Gone, PublicFrame, publicUrl } from "@/components/public";
import { fileUrl } from "@/lib/files";
import { fromApi } from "@/lib/server";
import { Rsvp } from "./rsvp";

export const metadata: Metadata = { title: "Invitation", robots: { index: false, follow: false } };

export default async function Page({ params }: { params: Promise<{ token: string }> }) {
  const token = encodeURIComponent((await params).token), d = await fromApi(`/public/invitations/${token}`);
  if (!d) return <Gone what="invitation" />;
  return <PublicFrame page={publicUrl(`/v/${token}`)}><div className="stack" style={{ gap: "var(--space-xl)" }}>
    <InvitationCard card={{ ...d, image: d.has_image ? fileUrl(`/public/invitations/${token}/image`) : null }} />
    {d.open ? <Rsvp token={token} host={d.host} /> : <p className="lead">{d.past ? "This event has started or is over." : `Replies are closed. Contact ${d.host} if you need to change your answer.`}</p>}
  </div></PublicFrame>;
}
