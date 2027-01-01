// The same tax calculation as the server (backend/app/tax.py), in whole paise. The form uses it to show the
// result while the person types, and the sample uses it in place of the server. What the server saves counts.
import { fromPaise, lineTotal } from "./format";

export const STATES: Record<string, string> = {
  "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand", "06": "Haryana", "07": "Delhi",
  "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram",
  "16": "Tripura", "17": "Meghalaya", "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
  "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka", "30": "Goa", "31": "Lakshadweep", "32": "Kerala",
  "33": "Tamil Nadu", "34": "Puducherry", "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh", "97": "Other Territory" };
/** By name, for a list to choose from. */
export const STATE_LIST = Object.entries(STATES).sort((a, b) => a[1].localeCompare(b[1]));
const UTGST = ["04", "26", "31", "35", "38", "97"];
const stateName = (code: string) => STATES[code] ? `${STATES[code]} (${code})` : "";

export type Tax = {
  kind: "tax" | "gst"; title: string; id_label: string; seller_id: string; seller_state: string; client_id: string; place_of_supply: string;
  reverse_charge: boolean; prices_include_tax: boolean; taxable: string; tax: string;
  parts: { name: string; amount: string }[]; items: { hsn: string; taxable: string; parts: { rate: string; amount: string }[] }[];
};
export type TaxForm = { tax_type?: string; client_tax_id?: string; place_of_supply?: string; reverse_charge?: boolean; prices_include_tax?: boolean;
  items: { quantity: string; unit_price: string; tax_rate?: string; hsn?: string }[] };

/** "8.875" -> 8875n. Null if it is not a rate from 0 to 100. Empty means 0. */
export function rate(v: string | undefined): bigint | null {
  const clean = (v ?? "").trim().replace(/\s*%$/, "");
  if (!clean) return 0n;
  if (!/^\d{1,3}(\.\d{1,3})?$/.test(clean)) return null;
  const [a, b = ""] = clean.split("."), n = BigInt(a + b.padEnd(3, "0"));
  return n <= 100000n ? n : null;
}
const nice = (thousandths: bigint, share: bigint) => { const s = (thousandths * 10n / share).toString().padStart(5, "0"); return `${s.slice(0, -4)}.${s.slice(-4)}`.replace(/\.?0+$/, ""); };
const half = (n: bigint, d: bigint) => (2n * n + d) / (2n * d);
export const placeOf = (f: Pick<TaxForm, "place_of_supply" | "client_tax_id">) => f.place_of_supply || (STATES[(f.client_tax_id ?? "").trim().slice(0, 2)] ? f.client_tax_id!.trim().slice(0, 2) : "");

/** The total, and the tax part in the same form as the server sends it. */
export function workOut(biz: any, f: TaxForm): { total: string; tax: Tax | null } {
  const amounts = f.items.map((i) => lineTotal(i.quantity, i.unit_price) ?? 0n), rates = f.items.map((i) => rate(i.tax_rate) ?? 0n);
  const add = (values: bigint[]) => values.reduce((a, b) => a + b, 0n);
  if (!rates.some(Boolean)) return { total: fromPaise(add(amounts)), tax: null };
  const gst = (f.tax_type || biz.default_tax) === "gst", place = gst ? placeOf(f) : "", split = gst && place === biz.state_code, included = !!f.prices_include_tax;
  const names = !gst ? [biz.tax_name || "Tax"] : split ? ["CGST", UTGST.includes(place) ? "UTGST" : "SGST"] : ["IGST"], share = BigInt(names.length);
  const each = amounts.map((a, n) => half(a * rates[n], share * (100000n + (included ? rates[n] : 0n))));
  const taxable = amounts.map((a, n) => included ? a - each[n] * share : a), part = add(each), tax = part * share, reverse = gst && !!f.reverse_charge;
  return { total: fromPaise(add(taxable) + (reverse ? 0n : tax)), tax: {
    kind: gst ? "gst" : "tax", title: gst ? "Tax Invoice" : "Invoice", id_label: gst ? "GSTIN" : "Tax number",
    seller_id: gst ? biz.gstin : biz.tax_number ?? "", seller_state: gst ? stateName(biz.state_code) : "", client_id: f.client_tax_id ?? "", place_of_supply: stateName(place),
    reverse_charge: reverse, prices_include_tax: included, taxable: fromPaise(add(taxable)), tax: fromPaise(tax),
    parts: names.map((name) => ({ name, amount: fromPaise(part) })),
    items: f.items.map((i, n) => ({ hsn: gst ? i.hsn ?? "" : "", taxable: fromPaise(taxable[n]), parts: names.map(() => ({ rate: nice(rates[n], share), amount: fromPaise(each[n]) })) })) } };
}
