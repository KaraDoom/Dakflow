"use client";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { Button, Confirm, ErrorNote, Load, Note, Status } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";

type Row = { provider: string; name: string; video: string; calendar: boolean; ready: boolean; connected: boolean; used_by: string[]; account?: string; use_busy?: boolean; add_events?: boolean; problem?: string };
const PROBLEMS: Record<string, string> = {
  old: "That page was open for too long. Press Connect again.", no: "Nothing was connected, because you did not say yes there.",
  scopes: "Nothing was connected, because a permission was missing. Connect again and tick every box.", failed: "It could not be connected. Try again in a minute.",
};

export default function Connections() { return <Suspense><Page /></Suspense>; }

function Page() {
  const from = useApi<Row[]>("/connections"), query = useSearchParams(), done = query.get("done"), problem = query.get("problem");
  return <Load from={from}>{(rows) => { const shown = rows.filter((r) => r.ready || r.connected), made = rows.find((r) => r.provider === done && r.connected);
    return <div className="stack">
      {made && <Note kind="ok"><span>{made.name} is connected.{made.calendar ? " Your coming appointments are on their way to it." : ""} For a new {made.video} link in each video meeting, choose it in the meeting type.</span></Note>}
      {problem && <Note kind="error"><span>{PROBLEMS[problem] ?? PROBLEMS.failed}</span></Note>}
      <p className="muted">With your calendar connected, clients cannot book when you are busy. Your calendar or Zoom can also make a new video link for each meeting.</p>
      {shown.length ? shown.map((r) => <One key={r.provider} r={r} reload={from.reload} />) : <Note><span>No calendar can be connected yet, because we have not switched this on. Contact us.</span></Note>}</div>; }}</Load>;
}

function One({ r, reload }: { r: Row; reload: () => Promise<void> }) {
  const { busy, error, run } = useAction();
  const connect = () => run(async () => { location.assign((await api("POST", `/connections/${r.provider}/start`)).url); });
  const set = (part: Partial<Row>) => run(async () => { await api("PUT", `/connections/${r.provider}`, { use_busy: r.use_busy, add_events: r.add_events, ...part }); await reload(); });
  const tick = (k: "use_busy" | "add_events", text: string, help: string) => <label className="check"><input type="checkbox" disabled={busy} checked={r[k]} onChange={(e) => set({ [k]: e.target.checked })} /><span>{text}<span className="help" style={{ display: "block" }}>{help}</span></span></label>;
  return <section className="section" aria-label={r.name}>
    <div className="row row--between"><h2>{r.name}</h2>{r.connected && <Status of={r.problem ? "failed" : "ok"} word={r.problem ? "Ended" : "Connected"} />}</div>
    {!r.connected ? <p className="muted">{r.calendar ? `Hides your busy times from clients, adds appointments to your calendar, and can make ${r.video} links.` : "Makes a new Zoom meeting for each video appointment."}</p>
      : <p className="wrap">{r.account}</p>}
    {r.problem && <Note kind="error"><span>{r.problem}</span></Note>}
    {r.connected && r.calendar && <div className="form">{tick("use_busy", "Do not offer times when I am busy there", "Clivoy reads only when you are busy, not what you do.")}{tick("add_events", "Add appointments to this calendar", "With the client’s name, email and phone.")}</div>}
    <ErrorNote error={error} />
    <div className="row">{(!r.connected || r.problem) && <Button main={!!r.problem} busy={busy} onClick={connect}>{r.connected ? "Connect again" : `Connect ${r.name}`}</Button>}
      {r.connected && <Confirm danger busy={busy} label="Disconnect" question={`Disconnect ${r.name}? Events and links that exist stay.`} yes="Disconnect" onYes={() => run(async () => { await api("DELETE", `/connections/${r.provider}`); await reload(); })} />}</div></section>;
}
