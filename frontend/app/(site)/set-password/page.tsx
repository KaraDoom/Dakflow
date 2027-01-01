"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Button, ErrorNote, Field } from "@/components/ui";
import { ZoneField } from "@/components/zone";
import { api, useAction } from "@/lib/api";

export default function SetPassword() {
  const { busy, error, run } = useAction(), [token, setToken] = useState<string | null>(null), [password, setPassword] = useState(""), [done, setDone] = useState<any>(null);
  const [zones, setZones] = useState<string[]>([]), [zone, setZone] = useState("");
  // A new business also chooses its time zone. The device usually knows it.
  const ask = () => api("GET", "/public/time-zones").then(({ names, old }) => {
    const here = Intl.DateTimeFormat().resolvedOptions().timeZone, mine = old[here] ?? here;
    setZone(names.includes(mine) ? mine : "Asia/Kolkata"); setZones(names);
  }, () => {}); // without the list they can still set a password, and choose the zone in Settings
  // The code sits after "#", so it never reaches server logs.
  useEffect(() => { document.title = "Choose a password | Clivoy"; setToken(location.hash.slice(1)); if (new URLSearchParams(location.search).has("new")) ask(); history.replaceState(null, "", location.pathname); }, []);
  if (done) return <main className="narrow"><h1>Password saved</h1><p>You can sign in now.</p><Link className="btn btn--main" href={done.admin ? "/admin/login" : "/login"}>Sign in</Link></main>;
  if (token === "") return <main className="narrow"><h1>This link is not complete</h1><p>Open the link from your email again, or <Link href="/forgot">ask for a new one</Link>.</p></main>;
  return <main className="narrow"><h1>Choose a password</h1>
    <form className="stack" noValidate onSubmit={(e) => { e.preventDefault(); run(async () => setDone(await api("POST", "/auth/set-password", { token, password, timezone: zone || null }))); }}>
      <Field label="New password" help="At least 10 characters. A few random words work well."><input type="password" name="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
      {zone && <ZoneField names={zones} value={zone} onChange={setZone} help="Where your business is. Your clients see times in this zone. You can change it later in Settings." />}
      <ErrorNote error={error} />{error?.status === 410 && <p className="small"><Link href="/forgot">Ask for a new link</Link></p>}
      <Button main type="submit" busy={busy} disabled={password.length < 10}>Save password</Button></form></main>;
}
