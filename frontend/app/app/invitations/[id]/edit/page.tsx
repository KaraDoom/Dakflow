"use client";
import { useParams } from "next/navigation";
import { InvitationForm } from "@/components/invitation";
import { Head, Load } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function EditInvitation() {
  const { id } = useParams<{ id: string }>(), from = useApi(`/invitations/${id}`);
  return <><Head title="Edit invitation" sub="The link stays the same. You can email your guests about the change after you save." back={[`/app/invitations/${id}`, "Back to invitation"]} /><Load from={from}>{(d) => <InvitationForm start={d} />}</Load></>;
}
