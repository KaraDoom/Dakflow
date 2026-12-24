"use client";
import { Button, ErrorNote, Status } from "@/components/ui";
import { api, useAction } from "@/lib/api";
import { dateTime } from "@/lib/format";

/** What the server really said. "Accepted" is never shown as "delivered". */
export function EmailResult({ send: x, onChange }: { send: any; onChange: () => void }) {
  const { busy, error, run } = useAction();
  const settle = (was_sent: boolean) => run(async () => { await api("POST", `/emails/${x.id}/resolve`, { was_sent }); onChange(); });
  return <div className="stack stack--tight">
    <p className="row"><Status of={x.bounced_at ? "bounced" : x.status} /><span className="small muted">{dateTime(x.bounced_at ?? x.at)}</span></p>
    {x.bounced_at ? <p className="small wrap">Accepted first, then returned: {x.bounce_detail || "no reason given"}</p>
      : x.response && <p className="small wrap">{x.code ? `Server replied ${x.code}: ` : ""}{x.response}</p>}
    {x.not_before && <p className="small muted">Next try after {dateTime(x.not_before)}.</p>}
    {x.status === "unknown" && <>
      <p className="small">We cannot tell if this email went out. Look in your email account’s sent folder, or ask the client. DakFlow will not send it again by itself.</p>
      <div className="row"><Button busy={busy} onClick={() => settle(true)}>It was sent</Button><Button busy={busy} onClick={() => settle(false)}>It was not sent</Button></div>
      <ErrorNote error={error} /></>}
  </div>;
}
