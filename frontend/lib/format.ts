/** Money arrives as text and is never turned into a float. */
export function money(value: string, currency = "INR"): string {
  if (currency !== "INR") { const [a, b = "00"] = value.split("."); return `${symbol(currency)}${a.replace(/\B(?=(\d{3})+(?!\d))/g, ",")}.${b.padEnd(2, "0")}`; }
  const [whole, paise = "00"] = value.split(".");
  const tail = whole.slice(-3);
  const head = whole.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ",");
  return `₹${head ? head + "," : ""}${tail}.${paise.padEnd(2, "0")}`;
}
/** Currencies without their own sign here show their code, such as "AED 120.00". The server has the same list. */
const SYMBOLS: Record<string, string> = { INR: "₹", USD: "$", EUR: "€", GBP: "£", AUD: "A$", BRL: "R$", CAD: "CA$", HKD: "HK$", MXN: "MX$", NZD: "NZ$", SGD: "S$" };
export const symbol = (currency: string) => SYMBOLS[currency] ?? `${currency} `;
/** What customers pay Clivoy in. The same as "currency" in backend/settings/plans.json. Their own invoices can use any currency. */
export const PLAN_CURRENCY = "USD";
/** Prices without .00, for plans. */
export const price = (value: string) => money(value, PLAN_CURRENCY).replace(/\.00$/, "");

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

// Appointments use the business's own time zone. India needs no label, others are named.
export const HOME = zone;
const parts = (v: string, tz: string, o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-IN", { ...o, timeZone: tz }).format(new Date(v));
export const time = (v: string, tz = zone) => parts(v, tz, { hour: "numeric", minute: "2-digit" });
export const when = (v: string, tz = zone) => `${parts(v, tz, { weekday: "short", day: "numeric", month: "short", year: "numeric" })}, ${time(v, tz)}${tz === zone ? "" : ` (${tz.replaceAll("_", " ")})`}`;
export const longDay = (v: string, tz = zone) => parts(v, tz, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
/** The day (2027-01-31) or time (14:30) as an input field needs it. */
export const dayIn = (v: string | Date, tz = zone) => new Intl.DateTimeFormat("en-CA", { timeZone: tz }).format(new Date(v));
export const clockIn = (v: string, tz = zone) => new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: tz }).format(new Date(v));
export const addDays = (day: string, n: number) => new Date(Date.parse(day + "T00:00:00Z") + n * 864e5).toISOString().slice(0, 10);
export const length = (minutes: number) => minutes < 60 ? `${minutes} minutes` : `${Math.floor(minutes / 60)} ${minutes < 120 ? "hour" : "hours"}${minutes % 60 ? ` ${minutes % 60} minutes` : ""}`;
