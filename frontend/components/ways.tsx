import { MapPin, Phone, Video, type LucideIcon } from "lucide-react";

export type Way = { kind: string; caller?: string; phone?: string; link?: string; make?: string; address?: string };
export const WAYS: Record<string, { name: string; icon: LucideIcon }> = {
  phone: { name: "Phone call", icon: Phone }, video: { name: "Video call", icon: Video },
  in_person: { name: "In person", icon: MapPin }, client_place: { name: "At the client’s address", icon: MapPin },
};
/** The accounts that can make a new video link for each meeting. */
export const MAKERS: Record<string, string> = { google: "Google Meet", microsoft: "Microsoft Teams", zoom: "Zoom" };
/** For the visitor, who is the client. */
export const wayName = (kind: string) => kind === "client_place" ? "At your address" : WAYS[kind].name;
export const isRemote = (w?: Way) => w?.kind === "phone" || w?.kind === "video";

/** What a visitor sees before booking. The video link comes with the confirmation. */
export function wayNote(w: Way, business: { name: string; address: string; phone: string }) {
  return w.kind === "phone" ? w.caller === "client" ? `You call ${w.phone || business.phone || business.name}` : `${business.name} calls you`
    : w.kind === "video" ? w.make ? `On ${MAKERS[w.make]}. You get the link by email` : "You get the link by email" : w.kind === "in_person" ? w.address || business.address : "You give the address below";
}
