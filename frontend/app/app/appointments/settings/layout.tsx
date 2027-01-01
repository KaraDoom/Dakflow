"use client";
import { Tabs } from "@/components/shell";
import { Head } from "@/components/ui";

export default function Layout({ children }: { children: React.ReactNode }) {
  return <><Head title="Booking settings" back={["/app/appointments", "Back to appointments"]} />
    <Tabs label="Booking settings" links={[["/app/appointments/settings", "Meeting types"], ["/app/appointments/settings/hours", "Working hours"], ["/app/appointments/settings/online", "Booking page"], ["/app/appointments/settings/connections", "Calendar and video"]]} />{children}</>;
}
