"use client";
import { useParams } from "next/navigation";
import { InvitationForm } from "@/components/invitation";
import { Head, Load } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function EditInvitation() {
  const { id } = useParams<{ id: string }>(), from = useApi(`/invitations/${id}`);
  return <><Head title="Edit invitation" sub="The link stays the same. Guests see the new details at once, but are not emailed." back={[`/app/invitations/${id}`, "Back to invitation"]} /><Load from={from}>{(d) => <InvitationForm start={d} />}</Load></>;
}
