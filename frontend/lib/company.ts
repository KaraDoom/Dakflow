import details from "@/company.json";

export type Company = typeof details;
/** The details of the company that runs Clivoy, from company.json. The admin panel can change them; see currentCompany. */
export const fileCompany = Object.fromEntries(Object.entries(details).map(([k, v]) => [k, v.trim()])) as Company;
/** The legal name, only if it says more than the name of the app. */
export const owner = (c: Company) => c.legal_name === "Clivoy" ? "" : c.legal_name;
export const phoneLink = (c: Company) => `tel:${c.phone.replace(/[^\d+]/g, "")}`;
