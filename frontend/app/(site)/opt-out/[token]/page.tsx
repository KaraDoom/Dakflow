"use client";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, ErrorNote, Load } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";

export default function OptOut() {
  const { token } = useParams<{ token: string }>(), from = useApi(`/public/opt-out/${token}`), { busy, error, run } = useAction(), [done, setDone] = useState(false);
  useEffect(() => { document.title = "Stop emails | DakFlow"; }, []);
  return <main className="narrow"><Load from={from}>{(d) => done
    ? <><h1>Emails stopped</h1><p>{d.business} can no longer email {d.email} through DakFlow.</p></>
    : <><h1>Stop these emails?</h1><p>{d.business} will not be able to email <strong className="wrap">{d.email}</strong> through DakFlow, including invoices and reminders.</p>
      <ErrorNote error={error} /><Button main busy={busy} onClick={() => run(async () => { await api("POST", `/public/opt-out/${token}`); setDone(true); })}>Stop emails</Button></>}</Load></main>;
}
