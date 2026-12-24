/** Money arrives as text and is never turned into a float. */
export function money(value: string): string {
  const [whole, paise = "00"] = value.split(".");
  const tail = whole.slice(-3);
  const head = whole.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ",");
  return `₹${head ? head + "," : ""}${tail}.${paise.padEnd(2, "0")}`;
}
/** Prices without .00, for plans. */
export const price = (value: string) => money(value).replace(/\.00$/, "");

const zone = "Asia/Kolkata";
export const date = (v?: string | null) => v ? new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: zone }).format(new Date(v.length === 10 ? v + "T12:00:00+05:30" : v)) : "";
export const dateTime = (v?: string | null) => v ? new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: zone }).format(new Date(v)) : "";
export const count = (n: number) => new Intl.NumberFormat("en-IN").format(n);
export const today = () => new Intl.DateTimeFormat("en-CA", { timeZone: zone }).format(new Date());
export const quantity = (v: string) => v.includes(".") ? v.replace(/\.?0+$/, "") : v;

/** quantity × price in whole paise, rounded half up like the server. Null if either is not a plain number. */
export function lineTotal(qty: string, unit: string): bigint | null {
  if (!/^\d{1,9}(\.\d{1,3})?$/.test(qty.trim()) || !/^\d{1,10}(\.\d{1,2})?$/.test(unit.trim())) return null;
  const scale = (v: string, places: number) => { const [a, b = ""] = v.trim().split("."); return BigInt(a + b.padEnd(places, "0")); };
  return (scale(qty, 3) * scale(unit, 2) + 500n) / 1000n;
}
export const fromPaise = (p: bigint) => { const s = p.toString().padStart(3, "0"); return `${s.slice(0, -2)}.${s.slice(-2)}`; };
