import "server-only";
import { headers } from "next/headers";

/** Read from the API on the server, passing on the visitor's address for rate limits. Null if not found. */
export async function fromApi<T = any>(path: string): Promise<T | null> {
  if (process.env.NEXT_PUBLIC_DEMO === "1") return (await import("./demo")).demo("GET", path) as Promise<T>;
  const h = await headers();
  const r = await fetch(`${process.env.API_URL || "http://localhost:8000"}/api${path}`, {
    cache: "no-store", headers: { "x-forwarded-for": h.get("x-forwarded-for") ?? "" }, signal: AbortSignal.timeout(10000),
  });
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`API answered ${r.status}`);
  return r.json();
}
