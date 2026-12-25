import NextLink from "next/link";
import { DEMO } from "@/lib/files";

/** The sample version does not load linked pages in advance. Vercel takes so many requests at once for a robot and blocks them. */
export default function Link(props: React.ComponentProps<typeof NextLink>) {
  return <NextLink {...props} prefetch={DEMO ? false : props.prefetch} />;
}
