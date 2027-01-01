"use client";
import { brand } from "@/components/brand";
import { InvitationCard } from "@/components/card";
import { Note } from "@/components/ui";
import { fileUrl } from "@/lib/files";
import { Rsvp } from "./rsvp";

export function InvitationView({ token, d }: { token: string; d: any }) {
  return <div className="stack branded" style={{ gap: "var(--space-xl)", ...brand(d.color) }}>
    {d.cancelled && <Note kind="error"><span>This event is cancelled. Contact {d.host} if you have questions.</span></Note>}
    <InvitationCard card={{ ...d, image: d.has_image ? fileUrl(`/public/invitations/${token}/image`) : null }} />
    {d.open ? <Rsvp token={token} d={d} /> : !d.cancelled && <p className="lead">{d.past ? "This event has started or is over." : `Replies are closed. Contact ${d.host} if you need to change your answer.`}</p>}
    {!d.cancelled && !d.past && <p><a href={fileUrl(`/public/invitations/${token}/event.ics`)}>Add this event to my calendar</a></p>}
  </div>;
}
