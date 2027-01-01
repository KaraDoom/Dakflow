import "server-only";
import { type Company, owner } from "./company";

/** The address search engines should show. The server sets PUBLIC_URL; the copy on Vercel points to the real site. */
export const siteUrl = () => (process.env.PUBLIC_URL || "https://clivoy.com").replace(/\/$/, "");
export const ABOUT = "Send proposals, invoices, bookings and invitations from your own email address, and see what happened to each one. Made for small businesses.";

/** The pages that search engines should list. */
export const PAGES = ["/", "/apply", "/contact", "/terms", "/privacy", "/refunds"];

/** What Google reads about the company, the site and its prices. Only real details: an empty one is left out. */
export function facts(c: Company, p: { currency: string; plans: { name: string; monthly_price: string; monthly_emails: number }[] }) {
  const url = siteUrl(), org = { "@id": `${url}/#company` };
  const data = { "@context": "https://schema.org", "@graph": [
    { "@type": "Organization", ...org, name: "Clivoy", legalName: owner(c) || undefined, url: `${url}/`, logo: `${url}/apple-icon.png`, email: c.email || undefined, telephone: c.phone || undefined, address: c.address || undefined },
    { "@type": "WebSite", "@id": `${url}/#site`, name: "Clivoy", url: `${url}/`, publisher: org },
    { "@type": "SoftwareApplication", name: "Clivoy", url: `${url}/`, description: ABOUT, applicationCategory: "BusinessApplication", operatingSystem: "Web", publisher: org,
      offers: p.plans.map((x) => ({ "@type": "Offer", name: x.name, description: `${x.monthly_emails} emails a month`, price: x.monthly_price, priceCurrency: p.currency, url: `${url}/#pricing`,
        priceSpecification: { "@type": "UnitPriceSpecification", price: x.monthly_price, priceCurrency: p.currency, unitCode: "MON" } })) },
  ] };
  return JSON.stringify(data).replace(/</g, "\\u003c"); // text from the admin panel can never close the script tag
}
