"use client";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Shell } from "@/components/ui";
import { api } from "@/lib/api";

const LINKS: [string, string][] = [["/admin", "Home"], ["/admin/applications", "Applications"], ["/admin/customers", "Customers"], ["/admin/payments", "Payments"],
  ["/admin/sending", "Sending health"], ["/admin/abuse", "Abuse reports"], ["/admin/activity", "Activity"]];

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  useEffect(() => { api("GET", "/admin/auth/me").then((m) => { if (!m.two_step_done) router.replace("/admin/login"); }, () => router.replace("/admin/login")); }, [router]);
  const out = async () => { await api("POST", "/auth/logout?admin=true").catch(() => {}); router.replace("/admin/login"); };
  return <Shell links={LINKS} home="/admin" name="DakFlow admin" onOut={out}>{children}</Shell>;
}
