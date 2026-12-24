"use client";
import { PaymentTable } from "@/components/payments";
import { Head, Load, Pager, useQuery } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function Payments() {
  const q = useQuery(), from = useApi(`/admin/payments?p=${q.page}`);
  return <><Head title="Payments" sub="To record one, open the customer." /><Load from={from}>{(d) => <><PaymentTable business rows={d.rows} /><Pager more={d.more} /></>}</Load></>;
}
