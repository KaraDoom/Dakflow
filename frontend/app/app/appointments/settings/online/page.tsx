"use client";
import { useEffect, useState } from "react";
import { brand, ColorField } from "@/components/brand";
import { AccountField, Copy, Share, useAccounts } from "@/components/send";
import { Button, ErrorNote, Field, Load, Note } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { fileUrl } from "@/lib/files";

export default function Online() {
  const from = useApi("/calendar");
  return <Load from={from}>{(d) => <>
    {d.taken_down && <Note kind="error"><span>We took your booking page down after a report. Contact us.</span></Note>}
    <Open start={d} reload={from.reload} />
    <Look key={d.page.slug} start={d} reload={from.reload} />
    {d.enabled && !d.taken_down && <Put url={d.url} types={d.services.filter((s: any) => s.active)} />}</>}</Load>;
}

function Open({ start, reload }: { start: any; reload: () => Promise<void> }) {
  const [enabled, setEnabled] = useState(start.enabled), accounts = useAccounts(start.smtp_account_id ?? ""), { busy, error, run } = useAction(), [saved, setSaved] = useState(false);
  useEffect(() => setSaved(false), [enabled, accounts.chosen]);
  return <>{start.enabled && !start.taken_down && <section className="stack"><h2>Your booking link</h2><p><a href={start.url} target="_blank" rel="noreferrer" className="wrap">{start.url}</a></p><Share url={start.url} text="Book an appointment" /></section>}
    <form className={start.enabled ? "section" : "stack"} noValidate onSubmit={(e) => { e.preventDefault(); run(async () => { await api("PUT", "/calendar", { enabled, smtp_account_id: accounts.chosen || null }); await reload(); setSaved(true); }); }}><div className="form">
      <h2>Online booking</h2>
      {!start.captcha_ready && <Note kind="warn"><span>Clients cannot book by themselves yet, because we have not switched this on. Contact us. You can already add appointments yourself.</span></Note>}
      <label className="check"><input type="checkbox" checked={enabled} disabled={!start.captcha_ready && !start.enabled} onChange={(e) => setEnabled(e.target.checked)} /><span>Let clients book with my link<span className="help" style={{ display: "block" }}>They see only your free times, never your appointments.</span></span></label>
      <AccountField from={accounts} />
      <ErrorNote error={error} />{saved && <Note kind="ok"><span>Saved.</span></Note>}
      <div><Button main={!start.enabled} type="submit" busy={busy} disabled={!start.captcha_ready && !start.enabled}>Save online booking</Button></div></div></form></>;
}

function Look({ start, reload }: { start: any; reload: () => Promise<void> }) {
  const { has_photo, has_logo, ...page } = start.page, [f, setF] = useState(page), { busy, error, run, clear } = useAction(), [saved, setSaved] = useState(false), [round, setRound] = useState(0);
  const on = (k: string) => ({ name: k, value: f[k], onChange: (e: any) => { setF({ ...f, [k]: e.target.value }); setSaved(false); } }), wrong = (k: string) => error?.field === k ? error.message : undefined;
  const host = start.url.slice(0, start.url.lastIndexOf("/") + 1).replace(/^https?:\/\//, "");
  const picture = (file?: File) => run(async () => { if (file) { const form = new FormData(); form.append("file", file); await api("POST", "/calendar/photo", form); } else await api("DELETE", "/calendar/photo"); await reload(); setRound(round + 1); });
  return <section className="section"><h2>How the page looks</h2><div className="pair">
    <form className="form" noValidate onChange={() => error && clear()} onSubmit={(e) => { e.preventDefault(); run(async () => { await api("PUT", "/calendar/page", f); await reload(); setSaved(true); }); }}>
      <Field label="Name in the link" error={wrong("slug") && (/^[a-z0-9-]+$/.test(f.slug) ? error!.message : "Use small letters, numbers and single dashes.")} help={f.slug !== page.slug ? "Links with the old name stop working when you save." : `${host}${f.slug}`}><input {...on("slug")} autoCapitalize="none" spellCheck={false} maxLength={60} /></Field>
      <Field label="Title" optional help={`Without one: “Book with ${start.business.name}”.`}><input {...on("title")} maxLength={100} autoComplete="off" /></Field>
      <Field label="Text under the title" optional><textarea {...on("intro")} rows={3} maxLength={1000} /></Field>
      <ColorField label="Color" value={f.color} onChange={(color) => { setF({ ...f, color }); setSaved(false); }} />
      <div className="row"><Field label="Your photo" optional help={has_logo ? "PNG, JPG or WebP. Your logo shows too." : "PNG, JPG or WebP. A logo can be added in Settings."}><input type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => picture(e.target.files?.[0])} /></Field>
        {has_photo && <Button busy={busy} onClick={() => picture()}>Remove photo</Button>}</div>
      <label className="check"><input type="checkbox" checked={f.notify} onChange={(e) => { setF({ ...f, notify: e.target.checked }); setSaved(false); }} /><span>Email me when a client books, moves or cancels<span className="help" style={{ display: "block" }}>These go to {start.business.email || "your sign-in address"} and do not use your emails.</span></span></label>
      {!["slug"].includes(error?.field ?? "") && <ErrorNote error={error} />}{saved && <Note kind="ok"><span>Saved.</span></Note>}
      <div><Button main type="submit" busy={busy}>Save the page</Button></div></form>
    <div className="stack branded" style={brand(f.color)}><p className="label">Clients see this</p><article className="card" aria-label="Preview"><div className="card__in"><div className="host">
      {has_logo && <img className="host__logo" src={fileUrl("/settings/logo")} alt="" />}{has_photo && <img key={round} className="host__photo" src={fileUrl(`/calendar/photo?${round}`)} alt="" />}
      <h3 className="big">{f.title || `Book with ${start.business.name}`}</h3>{f.intro && <p className="lines">{f.intro}</p>}</div>
      <div><span className="btn btn--main">Book this time</span></div></div></article></div></div></section>;
}

const attr = (v: string) => v.replaceAll("&", "&amp;").replaceAll('"', "&quot;").replaceAll("<", "&lt;");
function Put({ url, types }: { url: string; types: any[] }) {
  const [which, choose] = useState(url), [text, setText] = useState("Book a time"), home = new URL(url).origin, inner = which.replace("/book/", "/embed/");
  const button = `<a href="${which}" data-clivoy>${attr(text)}</a>\n<script src="${home}/embed.js" async></script>`, whole = `<iframe src="${inner}" title="${attr(text)}" style="width:100%;height:820px;border:0"></iframe>`;
  return <section className="section"><h2>Put it on your website and in your emails</h2><div className="form">
    <div className="two"><Field label="Opens"><select value={which} onChange={(e) => choose(e.target.value)}><option value={url}>All meeting types</option>{types.map((t) => <option key={t.id} value={t.url}>{t.name}</option>)}</select></Field>
      <Field label="Text on the button"><input value={text} maxLength={60} onChange={(e) => setText(e.target.value)} /></Field></div>
    <div className="stack stack--tight"><h3>A button on your website</h3><p className="help">Clients book in a window on top of your page. Paste this where the button should be.</p><pre className="code">{button}</pre><div><Copy text={button} label="Copy button code" /></div></div>
    <div className="stack stack--tight"><h3>The whole calendar inside a page</h3><pre className="code">{whole}</pre><div><Copy text={whole} label="Copy page code" /></div></div>
    <div className="stack stack--tight"><h3>Your email signature</h3><p className="help">Copy it, then paste it into the signature settings of Gmail, Outlook or another mail app.</p><p><a href={which} target="_blank" rel="noreferrer">{text || "Book a time"}</a></p>
      <div><Copy text={`${text}: ${which}`} html={`<a href="${which}">${attr(text)}</a>`} label="Copy signature link" /></div></div></div></section>;
}
