import Link from "@/components/link";
import type { Company } from "@/lib/company";

export const Updated = ({ on }: { on: string }) => <p className="small muted">Last updated {new Intl.DateTimeFormat("en-IN", { dateStyle: "long", timeZone: "UTC" }).format(new Date(on))}</p>;

/** "write to hello@…", or a link to the contact page while no email is set. */
export const WriteToUs = ({ email }: Pick<Company, "email">) => email ? <>write to <a href={`mailto:${email}`}>{email}</a></> : <>use our <Link href="/contact">contact page</Link></>;
