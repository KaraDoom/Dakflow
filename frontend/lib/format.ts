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

/** India, for the admin panel. The app of a customer uses the zone of that business, which its layout sets. */
export const HOME = "Asia/Kolkata";
let zone = HOME;
export const setZone = (z: string) => { zone = z; };
export const date = (v?: string | null) => v ? new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: v.length === 10 ? "UTC" : zone }).format(new Date(v)) : "";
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

const parts = (v: string, tz: string, o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-IN", { ...o, timeZone: tz }).format(new Date(v));
export const time = (v: string, tz = zone) => parts(v, tz, { hour: "numeric", minute: "2-digit" });
const plain = (v: string, tz: string) => `${parts(v, tz, { weekday: "short", day: "numeric", month: "short", year: "numeric" })}, ${time(v, tz)}`;
/** India time, or New York time, GMT-5. The difference is the one of that day. timeutil.py has the same. */
export const zoneLabel = (tz: string, v: string | Date = new Date()) => {
  if (tz === HOME || tz === "UTC") return tz === HOME ? "India time" : "UTC";
  const offset = new Intl.DateTimeFormat("en-US", { timeZone: tz, timeZoneName: "shortOffset" }).formatToParts(new Date(v || Date.now())).find((p) => p.type === "timeZoneName")!.value.replace("GMT+0", "GMT");
  return `${tz.split("/").pop()!.replaceAll("_", " ")} time, ${offset}`;
};
/** For clients, who may live somewhere else. */
export const whenNamed = (v: string, tz: string) => `${plain(v, tz)} (${zoneLabel(tz, v)})`;
/** In the app, where the zone of the business needs no name. */
export const when = (v: string, tz = zone) => tz === zone ? plain(v, tz) : whenNamed(v, tz);
/** The moment when clocks in the zone show this day and time. Empty while a date is only half typed. */
export const moment = (day: string, clock: string, tz: string) => {
  const wanted = Date.parse(`${day}T${clock}:00Z`), shown = (t: number) => Date.parse(`${dayIn(new Date(t), tz)}T${clockIn(new Date(t), tz)}:00Z`);
  if (Number.isNaN(wanted)) return "";
  const near = wanted - (shown(wanted) - wanted);
  if (Number.isNaN(near)) return "";
  return new Date(near - (shown(near) - wanted)).toISOString();
};
export const openUntil = (day: string, tz: string) => day && `${date(day)}, end of day (${zoneLabel(tz, moment(day, "23:59", tz))})`;
export const longDay = (v: string, tz = zone) => parts(v, tz, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
/** The day (2027-01-31) or time (14:30) as an input field needs it. */
export const dayIn = (v: string | Date, tz = zone) => new Intl.DateTimeFormat("en-CA", { timeZone: tz }).format(new Date(v));
export const clockIn = (v: string | Date, tz = zone) => new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: tz }).format(new Date(v));
export const addDays = (day: string, n: number) => new Date(Date.parse(day + "T00:00:00Z") + n * 864e5).toISOString().slice(0, 10);
export const length = (minutes: number) => minutes < 60 ? `${minutes} minutes` : `${Math.floor(minutes / 60)} ${minutes < 120 ? "hour" : "hours"}${minutes % 60 ? ` ${minutes % 60} minutes` : ""}`;

/** 15 minutes, 2 hours, 1 day. */
export const span = (minutes: number) => { const [n, unit] = minutes >= 1440 && minutes % 1440 === 0 ? [minutes / 1440, "day"] : minutes >= 60 && minutes % 60 === 0 ? [minutes / 60, "hour"] : [minutes, "minute"]; return `${n} ${unit}${n === 1 ? "" : "s"}`; };
export const myZone = () => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || HOME; } catch { return HOME; } };
export const monthName = (month: string) => new Intl.DateTimeFormat("en-IN", { month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(`${month}-15T00:00:00Z`));
export const addMonths = (month: string, n: number) => { const d = new Date(`${month}-15T00:00:00Z`); d.setUTCMonth(d.getUTCMonth() + n); return d.toISOString().slice(0, 7); };
/** The days of a month in whole weeks that start on Monday. Days outside the month are empty. */
export const weeks = (month: string) => {
  const first = new Date(`${month}-01T00:00:00Z`), before = (first.getUTCDay() + 6) % 7, days = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 0)).getUTCDate();
  return Array.from({ length: Math.ceil((before + days) / 7) * 7 }, (_, n) => n < before || n >= before + days ? "" : `${month}-${String(n - before + 1).padStart(2, "0")}`);
};
