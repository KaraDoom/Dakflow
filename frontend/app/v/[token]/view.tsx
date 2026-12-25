"use client";
import { InvitationCard } from "@/components/card";
import { fileUrl } from "@/lib/files";
import { Rsvp } from "./rsvp";

export function InvitationView({ token, d }: { token: string; d: any }) {
  return <div className="stack" style={{ gap: "var(--space-xl)" }}>
    <InvitationCard card={{ ...d, image: d.has_image ? fileUrl(`/public/invitations/${token}/image`) : null }} />
    {d.open ? <Rsvp token={token} host={d.host} /> : <p className="lead">{d.past ? "This event has started or is over." : `Replies are closed. Contact ${d.host} if you need to change your answer.`}</p>}
  </div>;
}
