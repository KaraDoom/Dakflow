"use client";
import { TypeForm } from "@/components/type-form";
import { Head, Load } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function NewType() {
  const from = useApi("/calendar");
  return <><Head title="Add meeting type" back={["/app/appointments/settings", "Back to meeting types"]} /><Load from={from}>{(d) => <TypeForm d={d} />}</Load></>;
}
