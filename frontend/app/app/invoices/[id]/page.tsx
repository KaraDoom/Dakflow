"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { EmailResult, Unblock } from "@/components/emails";
import { SendPanel } from "@/components/invoices";
import { Share } from "@/components/send";
import { InvoiceSheet } from "@/components/sheet";
import { Button, Confirm, ErrorNote, Head, Load, Note, Status } from "@/components/ui";
import { api, useAction, useApi } from "@/lib/api";
import { fileUrl } from "@/lib/files";
import { date } from "@/lib/format";

export default function Invoice() {
  const { id } = useParams<{ id: string }>(), router = useRouter();
  const from = useApi(`/invoices/${id}`, 8000), biz = useApi("/settings"), act = useAction();
  const [again, setAgain] = useState(false);
  const paid = (value: boolean) => act.run(async () => { await api("POST", `/invoices/${id}/paid`, { paid: value }); await from.reload(); });
  const remove = () => act.run(async () => { await api("DELETE", `/invoices/${id}`); router.replace("/app/invoices"); });
  return <Load from={from}>{(d) => {
    const open = d.status === "queued" || d.status === "unknown";
    return <>
      <Head title={`Invoice ${d.number}`} back={["/app/invoices", "Back to invoices"]}>
        {d.can_edit && <Link className="btn" href={`/app/invoices/${id}/edit`}>Edit</Link>}
        <a className="btn" href={fileUrl(`/invoices/${id}/pdf`)} target="_blank" rel="noreferrer">{d.sends.length ? "Open PDF" : "Preview PDF"}</a>
      </Head>
      <ErrorNote error={act.error} />
      {d.taken_down && <Note kind="error"><span>We took this invoice page down after a report. Contact us.</span></Note>}
      <div className="split">
        <InvoiceSheet inv={{ ...d, due_date: d.due_date ?? "", paid: d.payment_status === "paid", client: { name: d.client_name, address: [d.client_address, d.client_email].filter(Boolean).join("\n") },
          business: { name: biz.data?.name ?? "", address: biz.data?.address ?? "", email: biz.data?.email ?? "", phone: biz.data?.phone ?? "", logo: biz.data?.has_logo ? fileUrl("/settings/logo") : "" } }} />
        <div className="stack">
          <h2>Email</h2>
          <p><Status of={d.status} /></p>
          {d.blocked ? <Note kind="warn"><span>{d.blocked === "opt_out" ? "This client opted out of your emails" : "This email address bounced before"}, so Clivoy cannot email them. Download the PDF and share it another way.</span>{d.blocked !== "opt_out" && !d.sends.some((x: any) => x.blocked) && <Unblock email={d.client_email} onDone={from.reload} />}</Note>
            : d.check_tax ? <><Note kind="warn"><span>This invoice comes from an uploaded proposal, so Clivoy does not know its tax. Add the tax with Edit if you charge it.</span></Note>
              <label className="check"><input type="checkbox" disabled={act.busy} checked={false} onChange={() => act.run(async () => { await api("POST", `/invoices/${id}/tax-checked`); await from.reload(); })} /><span>I have checked the tax.</span></label></>
            : !d.taken_down && !open && (d.status === "sent" && !again ? <Button onClick={() => setAgain(true)}>Send again</Button>
              : <SendPanel ids={[id]} resend={d.status === "sent"} onCancel={again ? () => setAgain(false) : undefined} onSent={() => { setAgain(false); from.reload(); }} />)}
          {d.sends.length > 0 && <ul className="steps">{d.sends.map((x: any) => <li key={x.id}><EmailResult send={x} onChange={from.reload} /></li>)}</ul>}
          {d.proposal && <><h2>Proposal</h2><p><Link href={`/app/proposals/${d.proposal.id}`}>{d.proposal.title}</Link></p></>}
          {d.status !== "draft" && <><h2>Payment</h2>
            <p><Status of={d.payment_status} /> {d.paid_on && <span className="muted">on {date(d.paid_on)}</span>}</p>
            <div><Button busy={act.busy} onClick={() => paid(d.payment_status !== "paid")}>{d.payment_status === "paid" ? "Mark as unpaid" : "Mark as paid"}</Button></div></>}
          {d.url && <><h2>Share the link</h2><Share url={d.url} text={`Invoice ${d.number}`} />
            <p className="small muted">Anyone with this link can see the invoice.</p></>}
          {d.can_delete && <div><Confirm danger label="Delete draft" question="Delete this draft?" yes="Delete" onYes={remove} /></div>}
        </div>
      </div>
    </>;
  }}</Load>;
}
