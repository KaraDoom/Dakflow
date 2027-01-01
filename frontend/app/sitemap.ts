import type { MetadataRoute } from "next";
import { connection } from "next/server";
import { PAGES, siteUrl } from "@/lib/seo";

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  await connection();
  return PAGES.map((p) => ({ url: `${siteUrl()}${p}` }));
}
