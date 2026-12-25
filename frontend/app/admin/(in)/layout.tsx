"use client";
import { Flag, Gauge, History, House, Inbox, IndianRupee, Users } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { NavLink, Shell } from "@/components/shell";
import { api } from "@/lib/api";

const LINKS: NavLink[] = [{ href: "/admin", text: "Home", icon: House }, { href: "/admin/applications", text: "Applications", icon: Inbox }, { href: "/admin/customers", text: "Customers", icon: Users },
  { href: "/admin/payments", text: "Payments", icon: IndianRupee }, { href: "/admin/sending", text: "Sending health", icon: Gauge }, { href: "/admin/abuse", text: "Abuse reports", icon: Flag }];
const MORE: NavLink[] = [{ href: "/admin/activity", text: "Activity log", icon: History }];

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  useEffect(() => { api("GET", "/admin/auth/me").then((m) => { if (!m.two_step_done) router.replace("/admin/login"); }, () => router.replace("/admin/login")); }, [router]);
  const out = async () => { await api("POST", "/auth/logout?admin=true").catch(() => {}); router.replace("/admin/login"); };
  return <Shell links={LINKS} more={MORE} home="/admin" name="DakFlow admin" onOut={out}>{children}</Shell>;
}
