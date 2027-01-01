import Link from "next/link";
import { Confirm, Empty, Table } from "@/components/ui";
import { date, money, PLAN_CURRENCY } from "@/lib/format";

const KINDS: Record<string, string> = { plan: "Plan", extra: "Extra emails", smtp_setup: "SMTP set-up" };

export function PaymentTable({ rows, business, undo }: { rows: any[]; business?: boolean; undo?: (id: string) => void }) {
  if (!rows.length) return <Empty title="No payments yet" />;
  return <Table caption="Payments" rows={rows} columns={[
    { label: "For", main: true, cell: (r) => <>{business && <>{r.deleted ? `${r.business} (deleted)` : <Link href={`/admin/customers/${r.business_id}`}>{r.business}</Link>}<br /></>}{KINDS[r.kind]}{r.plan && <span className="sub">{r.plan}, {r.interval}</span>}</> },
    { label: "Paid on", cell: (r) => date(r.paid_on) }, { label: "Reference", cell: (r) => <>{r.method} {r.reference}{r.note && <span className="sub">{r.note}</span>}</> },
    { label: "Amount", right: true, cell: (r) => <>{r.undone_at ? <><s className="fig">{money(r.amount, PLAN_CURRENCY)}</s><span className="sub">Undone {date(r.undone_at)}</span></> : <span className="fig">{money(r.amount, PLAN_CURRENCY)}</span>}</> },
    ...(undo ? [{ label: "", right: true, cell: (r: any) => r.undone_at ? null : <Confirm danger label="Undo" question="What it paid for stops now. Sent emails stay counted." yes="Undo payment" onYes={() => undo(r.id)} /> }] : [])]} />;
}
