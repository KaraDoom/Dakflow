import Link from "@/components/link";
import { company, updated } from "@/lib/company";

export const Updated = () => <p className="small muted">Last updated {updated}</p>;

/** "write to hello@…", or a link to the contact page while no email is set. */
export const WriteToUs = () => company.email ? <>write to <a href={`mailto:${company.email}`}>{company.email}</a></> : <>use our <Link href="/contact">contact page</Link></>;
