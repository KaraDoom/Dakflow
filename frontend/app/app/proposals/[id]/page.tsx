"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { EmailResult, Unblock } from "@/components/emails";
import { ProposalPages, ProposalSheet, ProposalStatus, ProposalSummary } from "@/components/proposal";
import { SendProposal } from "@/components/proposals";
import { Share } from "@/components/send";
import { Button, Confirm, ErrorNote, Head, Load, Note, Status } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { fileUrl } from "@/lib/files";
import { dateTime, when } from "@/lib/format";

export default function Proposal() {
  const { id } = useParams<{ id: string }>(), router = useRouter(), from = useApi(`/proposals/${id}`, 8000), act = useAction();
  const [again, setAgain] = useState(false);
  const change = () => act.run(async () => { await api("POST", `/proposals/${id}/versions`); router.push(`/app/proposals/${id}/edit`); });
  const remove = () => act.run(async () => { const r = await api("DELETE", `/proposals/${id}`); if (r.gone) router.replace("/app/proposals"); else await from.reload(); });
  const invoice = () => act.run(async () => { await api("POST", `/proposals/${id}/invoice`); await from.reload(); });
  return <Load from={from}>{(d) => {
    const waiting = d.sends.some((x: any) => x.version === d.version && ["queued", "sending", "unknown"].includes(x.status)), old = d.versions.filter((v: any) => v.number !== d.version);
    const pdf = (version: number) => fileUrl(`/proposals/${id}/pdf?version=${version}`);
    return <>
      <Head title={d.title} sub={`For ${d.client_name}, ${d.client_email}`} back={["/app/proposals", "Back to proposals"]}>
        {d.can_edit && <Link className="btn" href={`/app/proposals/${id}/edit`}>Edit</Link>}
        {d.can_version && <Button busy={act.busy} onClick={change}>Make a new version</Button>}
        <a className="btn" href={pdf(d.version)} target="_blank" rel="noreferrer">{d.state === "draft" && d.source === "form" ? "Preview PDF" : "Open PDF"}</a>
      </Head>
      <ErrorNote error={act.error} />
      {d.taken_down && <Note kind="error"><span>We took this proposal page down after a report. Contact us.</span></Note>}
      {d.problem && <Note kind="warn"><span>{d.problem}</span><Link href={`/app/proposals/${id}/edit`}>Edit the proposal</Link></Note>}
      <div className="split">
        <div className="stack">{d.source === "pdf" ? <>{d.sheet && <ProposalSummary p={d.sheet} />}<ProposalPages title={d.title} pages={d.pages} src={(n) => fileUrl(`/proposals/${id}/pages/${n}?version=${d.version}`)} /></> : d.sheet && <ProposalSheet p={d.sheet} />}</div>
        <div className="stack">
          <h2>Status</h2>
          <p className="row"><ProposalStatus of={d.state} />{d.answered_at && <span className="small muted">{dateTime(d.answered_at)}</span>}</p>
          {d.state === "accepted" && <p className="wrap">Accepted by {d.answer_name}</p>}
          {d.state === "declined" && <p className="wrap">{d.answer_reason ? <>Reason: {d.answer_reason}</> : <span className="muted">The client gave no reason.</span>}</p>}
          {d.state === "expired" && <p className="muted">The client did not answer in time. Make a new version to send it again.</p>}
          {d.state === "accepted" && <><h2>Invoice</h2>
            {d.invoice ? <p><Link href={`/app/invoices/${d.invoice.id}`}>{d.invoice.number}</Link>{d.invoice.status === "draft" && ` is ready as a draft. ${d.invoice.check_tax ? "Check the tax before you send it." : "Check it, then send it."}`}</p>
              : <>{d.invoice_problem && <Note kind="warn"><span>The draft invoice could not be made. {d.invoice_problem}</span></Note>}<div><Button busy={act.busy} onClick={invoice}>Make draft invoice</Button></div></>}</>}
          {d.appointments.length > 0 && <><h2>Calls</h2><ul className="steps">{d.appointments.map((a: any) => <li key={a.id}><span><Link href={`/app/appointments/${a.id}`}>{when(a.starts_at, d.timezone)}</Link><span className="sub">{a.service}</span></span><Status of={a.status} /></li>)}</ul></>}
          {(d.can_send || d.sends.length > 0) && <h2>Email</h2>}
          {d.can_send && !d.problem && (d.blocked ? <Note kind="warn"><span>{d.blocked === "opt_out" ? "This client opted out of your emails" : "This email address bounced before"}, so Clivoy cannot email them.</span>{d.blocked !== "opt_out" && !d.sends.some((x: any) => x.blocked) && <Unblock email={d.client_email} onDone={from.reload} />}</Note>
            : !waiting && (d.state === "sent" && !again ? <div><Button onClick={() => setAgain(true)}>Send again</Button></div>
              : <SendProposal id={id} d={d} onCancel={again ? () => setAgain(false) : undefined} onSent={() => { setAgain(false); from.reload(); }} />))}
          {d.sends.length > 0 && <ul className="steps">{d.sends.map((x: any) => <li key={x.id}><div className="stack stack--tight">{d.versions.length > 1 && <strong>Version {x.version}</strong>}<EmailResult send={x} onChange={from.reload} /></div></li>)}</ul>}
          {d.url && <><h2>Share the link</h2><Share url={d.url} text={`Proposal: ${d.title}`} /><p className="small muted">Anyone with this link can read {d.state === "sent" ? "and answer " : ""}the proposal.</p></>}
          {old.length > 0 && <><h2>Other versions</h2><ul className="steps">{old.map((v: any) => <li key={v.number}><span><a href={pdf(v.number)} target="_blank" rel="noreferrer">Version {v.number}</a>{v.answer_reason && <span className="sub wrap">Reason: {v.answer_reason}</span>}</span><ProposalStatus of={v.state} /></li>)}</ul></>}
          {d.can_delete && <div><Confirm danger busy={act.busy} label="Delete draft" question="Delete this draft?" yes="Delete" onYes={remove} /></div>}
        </div>
      </div>
    </>;
  }}</Load>;
}
