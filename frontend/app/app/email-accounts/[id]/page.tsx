"use client";
import { useParams } from "next/navigation";
import { SmtpForm } from "@/components/smtp";
import { Empty, Head, Load } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function Edit() {
  const { id } = useParams<{ id: string }>(), from = useApi<any[]>("/smtp");
  return <><Head title="Change email account" back={["/app/email-accounts", "Back to email accounts"]} />
    <Load from={from}>{(rows) => { const a = rows.find((x) => x.id === id); return a ? <SmtpForm start={a} /> : <Empty title="This account was removed" />; }}</Load></>;
}
