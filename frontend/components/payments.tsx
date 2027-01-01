import Link from "@/components/link";
import { Empty, Table } from "@/components/ui";
import { date, money, PLAN_CURRENCY } from "@/lib/format";

const KINDS: Record<string, string> = { plan: "Plan", extra: "Extra emails", smtp_setup: "SMTP set-up" };

export function PaymentTable({ rows, business }: { rows: any[]; business?: boolean }) {
  if (!rows.length) return <Empty title="No payments yet" />;
  return <Table caption="Payments" rows={rows} columns={[
    { label: "For", main: true, cell: (r) => <>{business && <><Link href={`/admin/customers/${r.business_id}`}>{r.business}</Link><br /></>}{KINDS[r.kind]}{r.plan && <span className="sub">{r.plan}, {r.interval}</span>}</> },
    { label: "Paid on", cell: (r) => date(r.paid_on) }, { label: "Reference", cell: (r) => <>{r.method} {r.reference}{r.note && <span className="sub">{r.note}</span>}</> },
    { label: "Amount", right: true, cell: (r) => <span className="fig">{money(r.amount, PLAN_CURRENCY)}</span> }]} />;
}
