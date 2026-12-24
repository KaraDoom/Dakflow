"use client";
import { useRouter } from "next/navigation";
import { Note, Shell } from "@/components/ui";
import { api, useApi } from "@/lib/api";

const LINKS: [string, string][] = [["/app", "Home"], ["/app/invoices", "Invoices"], ["/app/appointments", "Appointments"], ["/app/invitations", "Invitations"],
  ["/app/emails", "Email activity"], ["/app/email-accounts", "Accounts"], ["/app/usage", "Plan"], ["/app/settings", "Settings"]];

export default function CustomerLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const me = useApi("/me");
  const out = async () => { await api("POST", "/auth/logout").catch(() => {}); router.replace("/login"); };
  return <Shell links={LINKS} home="/app" name="DakFlow" onOut={out}>
    {me.data?.status === "suspended" && <Note kind="error"><span>Your account is suspended. You can see your records, but nothing can be sent or changed. Contact us.</span></Note>}
    {children}
  </Shell>;
}
