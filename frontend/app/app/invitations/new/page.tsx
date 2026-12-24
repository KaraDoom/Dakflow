"use client";
import { InvitationForm } from "@/components/invitation";
import { Head } from "@/components/ui";

export default function NewInvitation() {
  return <><Head title="Create invitation" back={["/app/invitations", "Back to invitations"]} /><InvitationForm /></>;
}
