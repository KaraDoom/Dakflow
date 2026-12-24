"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Button, ErrorNote, Field, Head } from "@/components/ui";
import { api, useAction } from "@/lib/api";
import { REASONS } from "@/lib/reasons";

export default function Page() { return <Suspense><Report /></Suspense>; }

function Report() {
  const { busy, error, run } = useAction(), [done, setDone] = useState(false);
  const [f, setF] = useState({ page_url: useSearchParams().get("page") ?? "", reason: "", details: "", reporter_email: "" });
  const on = (k: keyof typeof f) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const wrong = (k: string) => error?.field === k ? error.message : undefined;
  if (done) return <main className="container pub stack"><Head title="Thank you" /><p>We will look at this page and take it down if it breaks our rules.</p></main>;
  return <main className="container pub stack"><Head title="Report a page" sub="Tell us about a DakFlow page that looks wrong or harmful." />
    <form className="form" noValidate onSubmit={(e) => { e.preventDefault(); run(async () => { await api("POST", "/public/abuse", { ...f, reporter_email: f.reporter_email || null }); setDone(true); }); }}>
      <Field label="Address of the page" error={wrong("page_url")}><input {...on("page_url")} type="url" autoComplete="off" /></Field>
      <Field label="What is wrong?"><select {...on("reason")}><option value="">Choose a reason</option>{Object.entries(REASONS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
      <Field label="Details" optional><textarea {...on("details")} /></Field>
      <Field label="Your email" optional help="Only if you want us to reply." error={wrong("reporter_email")}><input {...on("reporter_email")} type="email" autoComplete="email" /></Field>
      <ErrorNote error={error} /><div><Button main type="submit" busy={busy} disabled={!f.reason || !f.page_url}>Send report</Button></div></form></main>;
}
