"use client";
import { CalendarDays, FileSignature, FileText, House, Mail, MailOpen, Settings } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { NavLink, Shell, Tabs } from "@/components/shell";
import { Note } from "@/components/ui";
import { api, useApi } from "@/lib/api";

const LINKS: NavLink[] = [{ href: "/app", text: "Home", icon: House }, { href: "/app/proposals", text: "Proposals", icon: FileSignature }, { href: "/app/invoices", text: "Invoices", icon: FileText }, { href: "/app/appointments", text: "Appointments", icon: CalendarDays },
  { href: "/app/invitations", text: "Invitations", icon: MailOpen }, { href: "/app/emails", text: "Sent emails", icon: Mail }];
const MORE: NavLink[] = [{ href: "/app/settings", text: "Settings", icon: Settings, also: ["/app/email-accounts", "/app/usage"] }];
const SETTINGS: [string, string][] = [["/app/settings", "Business"], ["/app/email-accounts", "Email accounts"], ["/app/usage", "Plan"]];

export default function CustomerLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter(), path = usePathname();
  const me = useApi("/me");
  const out = async () => { await api("POST", "/auth/logout").catch(() => {}); router.replace("/login"); };
  return <Shell links={LINKS} more={MORE} home="/app" name="DakFlow" onOut={out}>
    {me.data?.status === "suspended" && <Note kind="error"><span>Your account is suspended. You can see your records, but nothing can be sent or changed. Contact us.</span></Note>}
    {SETTINGS.some(([href]) => href === path) && <Tabs label="Settings" links={SETTINGS} />}
    {children}
  </Shell>;
}
