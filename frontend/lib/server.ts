import "server-only";
import { headers } from "next/headers";
import plans from "@/plans.json";

/** The prices. A website without the app reads them from its own copy of the plans file. */
export const fromSite = async () => process.env.SITE_ONLY ? { plans } : (await fromApi("/public/site"))!;

/** Read from the API on the server, passing on the visitor's address for rate limits. Null if not found. */
export async function fromApi<T = any>(path: string): Promise<T | null> {
  const h = await headers();
  const r = await fetch(`${process.env.API_URL || "http://localhost:8000"}/api${path}`, {
    cache: "no-store", headers: { "x-forwarded-for": h.get("x-forwarded-for") ?? "" }, signal: AbortSignal.timeout(10000),
  });
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`API answered ${r.status}`);
  return r.json();
}
