import details from "@/company.json";

/** The details of the company that runs Clivoy. Edit them in company.json only. A page leaves out what is empty there. */
export const company = Object.fromEntries(Object.entries(details).map(([k, v]) => [k, v.trim()])) as typeof details;
export const phoneLink = `tel:${company.phone.replace(/[^\d+]/g, "")}`;
export const updated = new Intl.DateTimeFormat("en-IN", { dateStyle: "long", timeZone: "UTC" }).format(new Date(company.policies_updated));
