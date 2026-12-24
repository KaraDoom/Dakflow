"use client";
import { useEffect, useState } from "react";
import { Button, ErrorNote, Field } from "@/components/ui";
import { api, useAction } from "@/lib/api";

export default function Forgot() {
  const { busy, error, run } = useAction(), [email, setEmail] = useState(""), [done, setDone] = useState(false);
  useEffect(() => { document.title = "Forgot password | DakFlow"; }, []);
  return <main className="narrow"><h1>{done ? "Check your email" : "Forgot password"}</h1>
    {done ? <p>If {email} has an account, we sent it a link to choose a new password. The link works for 1 hour.</p>
      : <form className="stack" noValidate onSubmit={(e) => { e.preventDefault(); run(async () => { await api("POST", "/auth/forgot", { email }); setDone(true); }); }}>
        <Field label="Email"><input type="email" name="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        <ErrorNote error={error} /><Button main type="submit" busy={busy} disabled={!email.includes("@")}>Email me a link</Button></form>}</main>;
}
