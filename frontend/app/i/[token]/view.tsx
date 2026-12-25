"use client";
import { InvoiceSheet } from "@/components/sheet";
import { DEMO, fileUrl } from "@/lib/files";

export function InvoiceView({ token, inv }: { token: string; inv: any }) {
  return <div className="stack">
    <div className="row noprint" style={{ justifyContent: "flex-end" }}>{DEMO ? <button type="button" className="btn" onClick={() => print()}>Print or save as PDF</button> : <a className="btn" href={fileUrl(`/public/invoices/${token}/pdf`)}>Download PDF</a>}</div>
    <InvoiceSheet main inv={inv}>
      {!inv.paid && (inv.upi_url || inv.business.payment_link) && <div className={inv.upi_url ? "pay" : "stack"}>
        {inv.upi_url && <img src={inv.upi_qr} width="148" height="148" alt={`UPI QR code to pay ${inv.business.name}`} />}
        <div className="stack stack--tight">{inv.upi_url && <><p>Scan the code with any UPI app, or pay to <strong className="wrap">{inv.business.upi_id}</strong></p>
          <p className="noprint"><a className="btn btn--main" href={inv.upi_url}>Pay with a UPI app</a></p><p className="small muted noprint">The button works on a phone with a UPI app. Check the name before you pay.</p></>}
          {inv.business.payment_link && <p><a className="btn" href={inv.business.payment_link} rel="noreferrer nofollow">Pay online</a></p>}</div></div>}
    </InvoiceSheet></div>;
}
