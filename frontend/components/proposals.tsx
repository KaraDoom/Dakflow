"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ItemFields, TaxFields, useItems } from "@/components/items";
import { ProposalSheet, TEMPLATES } from "@/components/proposal";
import { AccountField, useAccounts } from "@/components/send";
import { Button, ErrorNote, Field } from "@/components/ui";
import { api, useAction, useApi, useKey } from "@/lib/api";
import { DEMO, fileUrl } from "@/lib/files";
import { addDays, count, fromPaise, lineTotal, symbol, today } from "@/lib/format";

/** `start` is the content of a draft. */
function useCommon(start?: any) {
  const [f, setF] = useState(() => ({ title: start?.title ?? "", client_name: start?.client_name ?? "", client_email: start?.client_email ?? "", expires_on: start?.expires_on ?? addDays(today(), 14) }));
  const on = (k: keyof typeof f) => ({ name: k, value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  return { f, on };
}
type Wrong = (k: string) => string | undefined;

function CommonFields({ of: { on }, wrong, children }: { of: ReturnType<typeof useCommon>; wrong: Wrong; children?: React.ReactNode }) {
  return <>
    <Field label="Title" error={wrong("title")}><input {...on("title")} maxLength={200} autoComplete="off" /></Field>
    <div className="two">
      <Field label="Client name" error={wrong("client_name")}><input {...on("client_name")} autoComplete="off" /></Field>
      <Field label="Client email" error={wrong("client_email")}><input {...on("client_email")} type="email" inputMode="email" autoComplete="off" /></Field>
    </div>
    {children}
  </>;
}
const Expiry = ({ of: { on }, wrong }: { of: ReturnType<typeof useCommon>; wrong: Wrong }) =>
  <Field label="Expiry date" error={wrong("expires_on")} help="The client can answer until the end of this day."><input {...on("expires_on")} type="date" /></Field>;

/** Write a proposal in DakFlow. `biz` is the answer of /settings. */
export function ProposalForm({ id, start, biz }: { id?: string; start?: any; biz: any }) {
  const router = useRouter(), { busy, error, run, clear } = useAction(), [key] = useKey(), common = useCommon(start), items = useItems(biz, start);
  const [more, setMore] = useState({ template: start?.template ?? "simple", client_address: start?.client_address ?? "", intro: start?.intro ?? "", terms: start?.terms ?? "" });
  const on = (k: keyof typeof more) => ({ name: k, value: more[k], onChange: (e: any) => setMore({ ...more, [k]: e.target.value }) });
  const wrong = (k: string) => error?.field?.endsWith(k) ? error.message : undefined;
  const save = (e: React.FormEvent) => { e.preventDefault(); run(async () => {
    const proposal = { ...common.f, ...more, ...items.body };
    const made = id ? (await api("PUT", `/proposals/${id}`, proposal), { id }) : await api("POST", "/proposals", { key, proposal });
    router.push(`/app/proposals/${made.id}`);
  }); };
  const look = { ...common.f, ...more, version: 1, date: today(), currency: biz.currency, total: items.result.total, tax: items.result.tax,
    intro: more.intro || "Your introduction goes here.", client: { name: common.f.client_name, address: "" },
    items: items.body.items.map((i) => ({ ...i, quantity: i.quantity || "1", unit_price: i.unit_price || "0.00", amount: fromPaise(lineTotal(i.quantity, i.unit_price) ?? 0n) })),
    business: { ...biz, logo: biz.has_logo ? fileUrl("/settings/logo") : "" } };
  return <form className="stack" onSubmit={save} onChange={() => error && clear()} noValidate>
    <fieldset className="field"><legend>Template</legend>
      <div className="looks">{TEMPLATES.map(([v, text]) => <label className="look" key={v}><input type="radio" name="template" value={v} checked={more.template === v} onChange={on("template").onChange} />
        <span className="look__page" aria-hidden="true" inert><span><ProposalSheet p={{ ...look, template: v }} /></span></span><span>{text}</span></label>)}</div></fieldset>
    <section className="form">
      <CommonFields of={common} wrong={wrong}><Field label="Client address" optional><textarea {...on("client_address")} rows={2} /></Field></CommonFields>
      <Field label="Introduction" optional error={wrong("intro")}><textarea {...on("intro")} rows={5} maxLength={5000} /></Field>
    </section>
    <ItemFields of={items} wrong={wrong} />
    <TaxFields of={items} wrong={wrong} />
    <section className="form">
      <Field label="Terms" optional error={wrong("terms")} help="For example, when the client pays and what is not included."><textarea {...on("terms")} rows={4} maxLength={10000} /></Field>
      <Expiry of={common} wrong={wrong} />
    </section>
    <ErrorNote error={error} />
    <div className="row"><Button main type="submit" busy={busy}>{id ? "Save changes" : "Save and review"}</Button><span className="small muted">Nothing is sent yet.</span></div>
  </form>;
}

/** Use a PDF that was made somewhere else. */
export function UploadForm({ id, start, currency }: { id?: string; start?: any; currency: string }) {
  const router = useRouter(), { busy, error, run, clear } = useAction(), [key] = useKey(), common = useCommon(start);
  const [total, setTotal] = useState(start?.total ?? ""), [file, setFile] = useState<File | null>(null);
  const wrong = (k: string) => error?.field?.endsWith(k) ? error.message : undefined;
  const save = (e: React.FormEvent) => { e.preventDefault(); run(async () => {
    const proposal = { ...common.f, total: total.trim() }, form = new FormData();
    if (file) form.append("file", file);
    let to = id;
    if (to) {
      if (file) await api("POST", `/proposals/${to}/file`, form); // first, because a refused file must not save half
      await api("PUT", `/proposals/${to}`, proposal);
    } else {
      form.append("key", key); form.append("proposal", JSON.stringify(proposal));
      to = (await api("POST", "/proposals/upload", form)).id as string;
    }
    router.push(`/app/proposals/${to}`);
  }); };
  return <form className="form" onSubmit={save} onChange={() => error && clear()} noValidate>
    <Field label={id ? "Replace the PDF" : "PDF file"} optional={!!id} error={wrong("file")} help={DEMO ? "This sample always shows its own example pages, not your file." : "Up to 3 MB and 30 pages. No password, scripts or attached files."}>
      <input type="file" name="file" accept="application/pdf,.pdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></Field>
    <CommonFields of={common} wrong={wrong} />
    <div className="two">
      <Field label={`Total (${symbol(currency).trim()})`} error={wrong("total")} help="The full amount, with any tax."><input name="total" inputMode="decimal" value={total} onChange={(e) => setTotal(e.target.value)} /></Field>
      <Expiry of={common} wrong={wrong} />
    </div>
    <ErrorNote error={error} />
    <div className="row"><Button main type="submit" busy={busy} disabled={!id && !file}>{id ? "Save changes" : "Upload and review"}</Button><span className="small muted">{busy ? "Checking the file." : "Nothing is sent yet."}</span></div>
  </form>;
}

const HELLO = "Here is our proposal. You can read it online, and accept or decline it on the same page.";

/** The short email with the "View proposal" button. */
export function SendProposal({ id, d, onSent, onCancel }: { id: string; d: any; onSent: () => void; onCancel?: () => void }) {
  const accounts = useAccounts(), usage = useApi("/usage"), [key, renew] = useKey(), { busy, error, run } = useAction();
  const [message, setMessage] = useState(HELLO), [attach, setAttach] = useState(false);
  if (accounts.none) return <AccountField from={accounts} />;
  const left = usage.data?.usage.left, again = d.state === "sent";
  const send = () => run(async () => { await api("POST", `/proposals/${id}/send`, { key, smtp_account_id: accounts.chosen, message, attach_pdf: attach }); renew(); onSent(); });
  return <section className="form" aria-label="Send">
    <ErrorNote error={error} />
    <Field label="Message" optional help="The email also has the title, the total, the expiry date and a “View proposal” button."><textarea value={message} maxLength={1000} rows={4} onChange={(e) => setMessage(e.target.value)} /></Field>
    <label className="check"><input type="checkbox" checked={attach} onChange={(e) => setAttach(e.target.checked)} /><span>Attach the PDF</span></label>
    <AccountField from={accounts} />
    <p className="small muted">This uses 1 email{left !== undefined && `. You have ${count(left)} left`}.{d.version > 1 && !again && " The old link closes when you send."}</p>
    <div className="row"><Button main busy={busy} disabled={!accounts.chosen} onClick={send}>{again ? "Send again" : "Send proposal"}</Button>{onCancel && <Button onClick={onCancel}>Go back</Button>}</div>
  </section>;
}
