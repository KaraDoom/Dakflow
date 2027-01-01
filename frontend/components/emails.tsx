"use client";
import { holdText } from "@/components/send";
import { Button, Confirm, ErrorNote, Status } from "@/components/ui";
import { api, useAction } from "@/lib/api";
import { dateTime } from "@/lib/format";

const KIND: Record<string, string> = { booking: "Confirmation", change: "Change", asked: "Request received", declined: "Not accepted", meet: "Invitation to book", event_remind: "Event reminder", event_change: "Event changed", event_cancel: "Event cancelled", event_place: "Place given", cancel: "Cancellation", kept: "Time not changed", reminder: "Reminder", invitation: "Invitation", proposal: "Proposal", mailing: "Bulk email" };
export const emailName = (x: any) => x.kind === "invoice" ? `Invoice ${x.about}`.trim() : `${KIND[x.kind]}${x.about ? `: ${x.about}` : ""}`;
export const emailPage = (x: any) => x.kind === "meet" ? "/app/appointments/settings" : `/app/${x.kind === "invoice" ? "invoices" : x.kind === "invitation" || x.kind.startsWith("event_") ? "invitations" : x.kind === "proposal" ? "proposals" : x.kind === "mailing" ? "bulk" : "appointments"}/${x.about_id}`;

/** After a bounce only. Somebody who opted out can never be unblocked here. */
export function Unblock({ email, onDone }: { email: string; onDone: () => void }) {
  const { busy, error, run } = useAction();
  return <div className="stack stack--tight"><div><Confirm busy={busy} label="Unblock this address" question="Is the address correct?" yes="Yes, unblock it" onYes={() => run(async () => { await api("POST", "/blocked/remove", { email }); onDone(); })} /></div><ErrorNote error={error} /></div>;
}

/** What the server really said. "Accepted" is never shown as "delivered". */
export function EmailResult({ send: x, onChange }: { send: any; onChange: () => void }) {
  const { busy, error, run } = useAction();
  const settle = (was_sent: boolean) => run(async () => { await api("POST", `/emails/${x.id}/resolve`, { was_sent }); onChange(); });
  return <div className="stack stack--tight">
    <p className="row"><Status of={x.bounced_at ? "bounced" : x.status} /><span className="small muted">{dateTime(x.bounced_at ?? x.at)}</span></p>
    {x.bounced_at ? <p className="small wrap">Accepted first, then returned: {x.bounce_detail || "no reason given"}</p>
      : x.response && <p className="small wrap">{x.code ? `Server replied ${x.code}: ` : ""}{x.response}</p>}
    {x.blocked && <><p className="small">Clivoy sends nothing more to {x.to} because it came back.</p><Unblock email={x.to} onDone={onChange} /></>}
    {x.hold && <p className="small"><strong>{holdText(x.hold)}</strong></p>}
    {x.not_before && <p className="small muted">{x.attempts ? "Next try after" : "Goes out on"} {dateTime(x.not_before)}.</p>}
    {x.kind === "reminder" && x.status === "queued" && <div><Confirm danger busy={busy} label="Cancel reminder" question={`${x.to} will not be reminded.`} yes="Cancel it" onYes={() => run(async () => { await api("POST", `/emails/${x.id}/cancel`); onChange(); })} /></div>}
    {x.status === "unknown" && <>
      <p className="small">We cannot tell if this email went out. Look in your email account’s sent folder, or ask the client. Clivoy will not send it again by itself.</p>
      <div className="row"><Button busy={busy} onClick={() => settle(true)}>It was sent</Button><Button busy={busy} onClick={() => settle(false)}>It was not sent</Button></div>
    </>}
    <ErrorNote error={error} />
  </div>;
}
