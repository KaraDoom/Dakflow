"use client";
import { AtSign, CalendarDays, FileSignature, FileText, House, Mail, MailOpen, Send, Settings } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { NavLink, Shell, Tabs } from "@/components/shell";
import { Button, Empty, Note } from "@/components/ui";
import { api, useApi } from "@/lib/api";
import { setZone } from "@/lib/format";

const LINKS: NavLink[] = [{ href: "/app", text: "Home", icon: House }, { href: "/app/proposals", text: "Proposals", icon: FileSignature }, { href: "/app/invoices", text: "Invoices", icon: FileText }, { href: "/app/appointments", text: "Appointments", icon: CalendarDays },
  { href: "/app/invitations", text: "Invitations", icon: MailOpen }, { href: "/app/bulk", text: "Bulk sending", icon: Send }, { href: "/app/emails", text: "Sent emails", icon: Mail },
  { href: "/app/email-accounts", text: "Email accounts", icon: AtSign }];
const MORE: NavLink[] = [{ href: "/app/settings", text: "Settings", icon: Settings, also: ["/app/usage"] }];
const SETTINGS: [string, string][] = [["/app/settings", "Business"], ["/app/usage", "Plan"]];

export default function CustomerLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter(), path = usePathname();
  const me = useApi("/me");
  // Every page below shows times in the zone of the business, so they wait for it.
  if (me.data) setZone(me.data.timezone);
  const byAdmin = me.data?.opened_by_admin, off: string[] = me.data?.features_off ?? [];
  const out = async () => { await api("POST", "/auth/logout").catch(() => {}); router.replace(byAdmin ? `/admin/customers/${byAdmin}` : "/login"); };
  const isOff = (href: string) => off.some((f) => href === `/app/${f}` || href.startsWith(`/app/${f}/`)) || off.includes("bulk") && ["/app/invoices/upload", "/app/appointments/upload"].includes(href);
  return <Shell links={LINKS.filter((l) => !isOff(l.href))} more={MORE} home="/app" name="Clivoy" onOut={out}>
    {byAdmin && <Note kind="warn"><span>You opened the account of <strong>{me.data.business}</strong> as the admin. Emails you send here go out from their address and count in their plan.</span><Button onClick={out}>Back to admin</Button></Note>}
    {me.data?.status === "suspended" && <Note kind="error"><span>Your account is suspended. You can see your records, but nothing can be sent or changed. Contact us.</span></Note>}
    {SETTINGS.some(([href]) => href === path) && <Tabs label="Settings" links={SETTINGS} />}
    {(me.data || me.error) && (isOff(path) ? <Empty title="This is turned off for your account"><p className="muted">Contact us to turn it on. Your records are kept.</p></Empty> : children)}
  </Shell>;
}
