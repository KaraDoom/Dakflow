import type { MetadataRoute } from "next";
import { connection } from "next/server";
import { siteUrl } from "@/lib/seo";

/* Private pages are not listed here on purpose. They answer "noindex" (see next.config.mjs), and a search engine
 * can only read that answer if it may open the page. */
export default async function robots(): Promise<MetadataRoute.Robots> {
  await connection(); // PUBLIC_URL is known when the server runs, not when it is built
  return { rules: { userAgent: "*", allow: "/", disallow: "/api/" }, sitemap: `${siteUrl()}/sitemap.xml` };
}
