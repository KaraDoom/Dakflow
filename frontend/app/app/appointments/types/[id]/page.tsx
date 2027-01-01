"use client";
import { useParams } from "next/navigation";
import { TypeForm } from "@/components/type-form";
import { Empty, Head, Load } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function EditType() {
  const { id } = useParams<{ id: string }>(), from = useApi("/calendar");
  return <Load from={from}>{(d) => { const x = d.services.find((s: any) => s.id === id && s.active);
    return <><Head title={x ? `Edit ${x.name}` : "Meeting type"} back={["/app/appointments/settings", "Back to meeting types"]} />{x ? <TypeForm d={d} start={x} /> : <Empty title="This meeting type was removed" />}</>; }}</Load>;
}
