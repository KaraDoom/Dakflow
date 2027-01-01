"use client";
import { Building2, Flag, Gauge, History, House, Inbox, CircleDollarSign, PenLine, SlidersHorizontal, Tag, Users } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { NavLink, Shell } from "@/components/shell";
import { api } from "@/lib/api";
import { HOME, setZone } from "@/lib/format";

const LINKS: NavLink[] = [{ href: "/admin", text: "Home", icon: House }, { href: "/admin/applications", text: "Applications", icon: Inbox }, { href: "/admin/customers", text: "Customers", icon: Users }, { href: "/admin/email", text: "Write email", icon: PenLine },
  { href: "/admin/payments", text: "Payments", icon: CircleDollarSign }, { href: "/admin/sending", text: "Sending health", icon: Gauge }, { href: "/admin/abuse", text: "Abuse reports", icon: Flag }];
const MORE: NavLink[] = [{ href: "/admin/set-up", text: "Set-up", icon: SlidersHorizontal }, { href: "/admin/prices", text: "Prices", icon: Tag }, { href: "/admin/company", text: "Company details", icon: Building2 }, { href: "/admin/activity", text: "Activity log", icon: History }];

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  useEffect(() => { api("GET", "/admin/auth/me").then((m) => { if (!m.two_step_done) router.replace("/admin/login"); }, () => router.replace("/admin/login")); }, [router]);
  setZone(HOME);
  const out = async () => { await api("POST", "/auth/logout?admin=true").catch(() => {}); router.replace("/admin/login"); };
  return <Shell links={LINKS} more={MORE} home="/admin" name="Clivoy admin" onOut={out}>{children}</Shell>;
}
