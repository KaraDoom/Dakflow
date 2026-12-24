"use client";
import { SmtpForm } from "@/components/smtp";
import { Head } from "@/components/ui";

export default function New() {
  return <><Head title="Connect an email account" sub="Your invoices will go out from this address." back={["/app/email-accounts", "Back to email accounts"]} /><SmtpForm /></>;
}
