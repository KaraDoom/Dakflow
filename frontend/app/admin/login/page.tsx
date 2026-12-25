"use client";
import Link from "@/components/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, ErrorNote, Field } from "@/components/ui";
import { api, useAction } from "@/lib/api";

export default function AdminLogin() {
  const router = useRouter(), { busy, error, run, clear } = useAction();
  const [step, setStep] = useState<"password" | "setup" | "code">("password");
  const [email, setEmail] = useState(""), [password, setPassword] = useState(""), [code, setCode] = useState(""), [setup, setSetup] = useState<any>(null);
  const begin = async () => setSetup(await api("POST", "/admin/auth/two-step/setup"));
  useEffect(() => { document.title = "Admin sign in | DakFlow";
    api("GET", "/admin/auth/me").then((m) => { if (m.two_step_done) router.replace("/admin"); }, () => {}); }, [router]);
  const login = (e: React.FormEvent) => { e.preventDefault(); run(async () => {
    const r = await api("POST", "/admin/auth/login", { email, password });
    setPassword("");
    if (r.needs_setup) await begin();
    setStep(r.needs_setup ? "setup" : "code");
  }); };
  const verify = (e: React.FormEvent) => { e.preventDefault(); run(async () => { await api("POST", "/admin/auth/two-step/verify", { code: code.trim() }); router.replace("/admin"); }); };
  return <main className="narrow">
    <h1>{step === "password" ? "Admin sign in" : step === "setup" ? "Turn on two-step verification" : "Enter your code"}</h1>
    {step === "password" ? <form className="stack" onSubmit={login} noValidate>
      <Field label="Email"><input type="email" name="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
      <Field label="Password"><input type="password" name="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
      <ErrorNote error={error} /><Button main type="submit" busy={busy}>Continue</Button><p className="small"><Link href="/forgot">Forgot password?</Link></p></form>
      : <form className="stack" onSubmit={verify} noValidate>
        {setup && step === "setup" ? <><p>Scan this with an authenticator app on your phone, such as Google Authenticator. Then type the 6-digit code it shows.</p>
          <img src={setup.qr} width="220" height="220" alt="QR code for your authenticator app" /><p className="small muted wrap">Cannot scan? Type this key into the app: <span className="fig">{setup.secret}</span></p></>
          : <p>Open your authenticator app and type the 6-digit code for DakFlow.</p>}
        <Field label="Code"><input name="code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} /></Field>
        <ErrorNote error={error} /><Button main type="submit" busy={busy}>Sign in</Button>
        <p className="small"><button type="button" className="link" onClick={() => { clear(); setStep("password"); }}>Start again</button></p></form>}
  </main>;
}
