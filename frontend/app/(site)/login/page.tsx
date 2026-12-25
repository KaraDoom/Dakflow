"use client";
import Link from "@/components/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, ErrorNote, Field } from "@/components/ui";
import { api, useAction } from "@/lib/api";

export default function Login() {
  const router = useRouter(), { busy, error, run } = useAction(), [email, setEmail] = useState(""), [password, setPassword] = useState("");
  useEffect(() => { document.title = "Sign in | DakFlow"; }, []);
  return <main className="narrow"><h1>Sign in</h1>
    <form className="stack" noValidate onSubmit={(e) => { e.preventDefault(); run(async () => { await api("POST", "/auth/login", { email, password }); router.replace("/app"); }); }}>
      <Field label="Email"><input type="email" name="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
      <Field label="Password"><input type="password" name="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
      <ErrorNote error={error} /><Button main type="submit" busy={busy}>Sign in</Button></form>
    <p className="small"><Link href="/forgot">Forgot password?</Link></p><p className="small muted">No account? <Link href="/apply">Apply for one</Link>.</p></main>;
}
