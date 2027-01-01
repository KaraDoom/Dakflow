// Made-up data for the sample version (NEXT_PUBLIC_DEMO=1). It replaces the API completely: nothing is sent,
// and changes stay in this browser. The real app never loads this file.
import { pictureKey } from "./files";
import { addDays, dayIn, fromPaise, lineTotal } from "./format";
import { placeOf, rate, STATES, workOut } from "./tax";

type Row = Record<string, any>;
const today = dayIn(new Date());
const at = (days: number, clock = "10:00") => new Date(`${addDays(today, days)}T${clock}:00+05:30`).toISOString();
const plus = (iso: string, minutes: number) => new Date(Date.parse(iso) + minutes * 6e4).toISOString();
const local = (v: string) => new Date(v.length === 16 ? `${v}:00+05:30` : v).toISOString();
const link = (path: string) => `${typeof location === "undefined" ? "" : location.origin}${path}`;
const sum = (rows: Row[]) => fromPaise(rows.reduce((a, r) => a + BigInt(r.total.replace(".", "")), 0n));
let last = 100;
const newId = () => `s${++last}`;
class DemoError extends Error { constructor(message: string, public status = 400) { super(message); } }

const biz: Row = { name: "Example Studio", email: "hello@example.com", phone: "+91 90000 00000", address: "12 Sample Street\nPune 411001", upi_id: "", payment_link: "https://example.com/pay", invoice_prefix: "INV-", next_invoice_number: 48, has_logo: false,
  currency: "INR", default_tax: "tax", gstin: "27ABCDE1234F1Z0", state_code: "27", tax_name: "Tax", tax_number: "", tax_invoice_prefix: "GST/", next_tax_invoice_number: 1, email_shows_tax: false };
const GST_RATES = ["0", "0.25", "1.5", "3", "5", "12", "18", "40"];
const CURRENCIES = [["INR", "Indian rupee"], ["USD", "US dollar"], ["EUR", "Euro"], ["GBP", "British pound"], ["AED", "UAE dirham"], ["AUD", "Australian dollar"], ["CAD", "Canadian dollar"], ["SGD", "Singapore dollar"]].map(([code, name]) => ({ code, name }));
const taxYear = (day: string) => { const y = Number(day.slice(2, 4)) - (day.slice(5, 7) < "04" ? 1 : 0); return `${String(y).padStart(2, "0")}-${String((y + 1) % 100).padStart(2, "0")}`; };
/** What is wrong with a GSTIN, in the words of the server. */
function gstinProblem(v: string, label: string): string {
  if (v.length !== 15) return `${label} must have 15 characters, but this one has ${v.length}.`;
  if (!/^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/.test(v) || !STATES[v.slice(0, 2)]) return `${label} is not valid. It should look like 27ABCDE1234F1Z5.`;
  const code = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ", total = [...v.slice(0, 14)].reduce((a, c, n) => { const p = code.indexOf(c) * (n % 2 + 1); return a + Math.floor(p / 36) + p % 36; }, 0);
  return code[(36 - total % 36) % 36] === v[14] ? "" : `${label} is not valid. One of its characters is wrong.`;
}
/** Checks and calculates an invoice like the server, with fewer rules. */
function taxed(f: Row): Row {
  const type = f.tax_type || biz.default_tax, client_tax_id = (f.client_tax_id ?? "").trim().toUpperCase(), rates = f.items.map((i: Row) => rate(i.tax_rate));
  if (rates.includes(null)) throw new DemoError("Tax rate must be a number between 0 and 100.");
  const on = rates.some(Boolean), gst = on && type === "gst";
  if (gst) {
    if (!biz.gstin) throw new DemoError("Only a business with a GSTIN can charge GST. Add your GSTIN in Settings, or use plain tax.");
    const wrong = client_tax_id && gstinProblem(client_tax_id, "Client GSTIN"), odd = f.items.find((i: Row) => i.tax_rate && !GST_RATES.includes(i.tax_rate));
    if (wrong) throw new DemoError(wrong);
    if (odd) throw new DemoError(`Tax rate ${odd.tax_rate}% is not a GST rate. Use one of: ${GST_RATES.join(", ")}.`);
    if (client_tax_id && f.items.some((i: Row) => !i.hsn)) throw new DemoError("HSN/SAC is empty. It is needed when the client has a GSTIN.");
    if (!placeOf({ ...f, client_tax_id })) throw new DemoError("Place of supply is empty. Choose the state where the client gets the goods or service.");
    if (f.reverse_charge && f.prices_include_tax) throw new DemoError("With reverse charge, prices cannot include tax. Enter prices without tax.");
  }
  const items = f.items.map((x: Row) => ({ ...x, tax_rate: x.tax_rate || "0", hsn: gst ? x.hsn ?? "" : "", amount: fromPaise(lineTotal(x.quantity, x.unit_price) ?? 0n) }));
  const details = on ? { client_tax_id, place_of_supply: gst ? placeOf({ ...f, client_tax_id }) : "", reverse_charge: gst && !!f.reverse_charge, prices_include_tax: !!f.prices_include_tax } : { client_tax_id: "", place_of_supply: "", reverse_charge: false, prices_include_tax: false };
  return { ...details, items, currency: biz.currency, tax_type: on ? type : "", ...workOut(biz, { ...f, ...details, items, tax_type: type }) };
}
const numberFor = (i: Row) => i.tax_type === "gst" ? `${biz.tax_invoice_prefix}${taxYear(i.issue_date)}/${String(biz.next_tax_invoice_number++).padStart(4, "0")}` : `${biz.invoice_prefix}${String(biz.next_invoice_number++).padStart(4, "0")}`;
/** A new draft, or a changed one. It gets a new number when it moves between GST and other invoices. */
function saveInvoice(f: Row, old?: Row): Row {
  if (!f.client_name || !f.client_email) throw new DemoError("Enter the client’s name and email.");
  const part = taxed(f), i = old ?? { ...invoice(0, "draft", 0), id: newId(), number: "", notes: "" };
  const moved = !old || (old.tax_type === "gst") !== (part.tax_type === "gst");
  Object.assign(i, f, part);
  if (moved) i.number = numberFor(i);
  if (!old) invoices.unshift(i);
  return i;
}
const find = (rows: Row[], id: string): Row => { const row = rows.find((r) => r.id === id); if (!row) throw new DemoError("Not found. Changes in the sample stay in the browser where you made them.", 404); return row; };
const pick = (r: Row, ...keys: string[]) => Object.fromEntries(keys.map((k) => [k, r[k]]));
const company = () => pick(biz, "name", "address", "phone", "email");
const smtp: Row[] = [
  { id: "m1", label: "Studio email", from_name: "Example Studio", from_email: "hello@example.com", host: "smtp.example.com", port: 465, security: "ssl", username: "hello@example.com", daily_limit: 200, status: "ok", status_detail: "", tested_at: at(-12), spf: "pass", dkim: "pass", dmarc: "missing", checked_at: at(-12), check_waiting: false, check_problem: "", verified: false, free_address: false, today_limit: 10, limit_reached: false, reminders_today: 1, needs_bounce_inbox: false,
    dns_fixes: [{ check: "dmarc", text: "Add this record.", remove: [], records: [{ type: "TXT", name: "_dmarc", full_name: "_dmarc.example.com", value: "v=DMARC1; p=none" }] }], pause_reason: "", imap_host: "imap.example.com", imap_port: 993, imap_username: "hello@example.com", imap_status: "ok", imap_detail: "", paused_until: null, sent_today: 6, waiting: 3 },
];
const send = (kind: string, about: string, about_id: string, to: string, when: string, more: Row = {}): Row => ({ id: newId(), batch_id: "b1", kind, about, about_id, to, status: "accepted", code: 250, response: "2.0.0 OK, queued", attempts: 1, not_before: null, at: when, bounced_at: null, bounce_kind: "", bounce_detail: "", ...more });

const CLIENTS: [string, string][] = [["Asha Rao", "asha@example.org"], ["Bright Bakery", "accounts@bakery.example"], ["Dev Mehta", "dev@example.org"], ["Green Leaf Cafe", "office@greenleaf.example"], ["Imran Shaikh", "imran@example.org"], ["Lotus Events", "hello@lotus.example"], ["Nisha Verma", "nisha@example.org"]];
const WORK = [["Shop photography, one day", "1", "15000.00"], ["Edited pictures", "14", "250.00"], ["Family portrait session", "1", "6500.00"], ["Menu design", "2", "2250.50"]];
const invoice = (n: number, status: string, days: number, paid = false): Row => {
  const [client_name, client_email] = CLIENTS[n % CLIENTS.length], items = [WORK[n % 4], ...(n % 2 ? [WORK[(n + 1) % 4]] : [])].map(([description, quantity, unit_price]) => ({ description, quantity, unit_price, amount: fromPaise(lineTotal(quantity, unit_price)!) }));
  // A mix: GST to another state, GST in the same state, plain tax, and no tax.
  const kind = ({ 46: ["gst", "29"], 44: ["gst", "27"], 42: ["tax", ""], 40: ["gst", "27"] } as Record<number, string[]>)[n];
  const part = taxed({ tax_type: kind?.[0] ?? "tax", place_of_supply: kind?.[1] ?? "", items: items.map((i) => ({ ...i, hsn: "9983", tax_rate: !kind ? "" : kind[0] === "gst" ? "18" : "10" })) });
  const number = kind?.[0] === "gst" ? `GST/${taxYear(addDays(today, -days))}/${String(n - 38).padStart(4, "0")}` : `INV-${String(n).padStart(4, "0")}`, id = `i${n}`;
  const sends = status === "draft" ? [] : [send("invoice", number, id, client_email, at(-days, "11:20"),
    status === "failed" ? { status: "failed", code: 550, response: "5.1.1 This mailbox does not exist" } : status === "unknown" ? { status: "unknown", code: null, response: "Connection lost before the server answered" } : status === "queued" ? { status: "queued", code: null, response: "", attempts: 0 } : {})];
  return { id, number, status, payment_status: paid ? "paid" : "unpaid", client_name, client_email, issue_date: addDays(today, -days), due_date: addDays(today, 14 - days), taken_down: false, client_address: "Pune", notes: "Thank you for your business.", paid_on: paid ? addDays(today, 3 - days) : null, ...part, sends, blocked: null };
};
const invoices = [invoice(47, "draft", 0), invoice(46, "sent", 1), invoice(45, "unknown", 2), invoice(44, "sent", 3), invoice(43, "failed", 5), invoice(42, "sent", 8, true), invoice(41, "sent", 11, true), invoice(40, "sent", 15), invoice(39, "sent", 19, true), invoice(38, "sent", 24, true)];
biz.next_tax_invoice_number = 9; // after the made-up ones above

const calendar: Row = { enabled: true, timezone: "Asia/Kolkata", smtp_account_id: "m1", hours: [...Array(5).fill([["10:00", "13:00"], ["14:00", "18:00"]]), [["10:00", "14:00"]], []], taken_down: false, captcha_ready: true,
  services: [{ id: "v1", name: "Portrait session", minutes: 60, active: true }, { id: "v2", name: "First meeting", minutes: 30, active: true }], blocked: [{ day: addDays(today, 9), note: "Holiday" }] };
const appointment = (id: string, client: number, service: number, start: string, more: Row = {}, reminder: Row = {}): Row => {
  const s = calendar.services[service], [client_name, client_email] = CLIENTS[client];
  const due = plus(start, -1440), sent = due < new Date().toISOString();
  return { id, service: s.name, service_id: s.id, minutes: s.minutes, starts_at: start, ends_at: plus(start, s.minutes), status: "booked", client_name, client_email, client_phone: "+91 90000 0000" + client, source: "link", requested_start: null, email_problem: "", taken_down: false, note: "",
    sends: [send("reminder", s.name, id, client_email, due, sent ? reminder : { status: "queued", code: null, response: "", attempts: 0, not_before: due, ...reminder }), send("booking", s.name, id, client_email, at(-4, "15:05"))], ...more };
};
const appointments = [
  appointment("a1", 0, 0, at(1, "11:00"), { status: "confirmed" }), appointment("a2", 2, 1, at(1, "15:00"), {}, { status: "failed", code: 550, response: "5.1.1 This mailbox does not exist" }),
  appointment("a3", 4, 0, at(3, "10:00"), { requested_start: at(4, "14:00") }), appointment("a4", 6, 1, at(6, "16:30"), { source: "form", note: "Wants pictures for a new website." }),
  appointment("a5", 1, 0, at(7, "10:00"), { source: "csv" }), appointment("a6", 3, 1, at(-2, "12:00"), { status: "confirmed" }), appointment("a7", 5, 0, at(5, "14:00"), { status: "cancelled" })];

const guests: Row[] = ["Asha Rao|yes|2", "Dev Mehta|yes|1", "Imran Shaikh|maybe|2", "Nisha Verma|yes|4", "Kabir Sen|no|0", "Tara Joshi|yes|2"].map((g, n) => { const [name, answer, count] = g.split("|"); return { id: `g${n}`, name, contact: `+91900000000${n}`, answer, guests: Number(count), at: at(-n, "18:10") }; });
const invitations: Row[] = [
  { id: "e1", title: "Our new studio opens", starts_at: at(18, "18:30"), place: "Example Studio\n12 Sample Street, Pune", message: "Come and see the new space. There will be music, food and a free portrait for every guest.", rsvp_open: true, taken_down: false, has_image: true, guests, emails: { accepted: 24, failed: 1 },
    problems: [send("invitation", "Our new studio opens", "e1", "old-address@example.org", at(-3), { status: "failed", code: 550, response: "5.1.1 This mailbox does not exist" })] },
  { id: "e2", title: "Photo walk by the river", starts_at: at(-20, "07:00"), place: "Riverside, Pune", message: "", rsvp_open: true, taken_down: false, has_image: false, guests: guests.slice(0, 3), emails: {}, problems: [] }];

/** Proposals. Each version keeps its own copy, like on the server. */
const offerSheet = (v: Row, source: string): Row => ({ ...(source === "pdf" ? { items: [], total: v.total, currency: biz.currency, tax: null } : pick(taxed(v.content), "items", "total", "currency", "tax")), ...pick(v.content, "title", "expires_on"),
  template: v.content.template ?? "simple", intro: v.content.intro ?? "", terms: v.content.terms ?? "", version: v.number, date: today, timezone: calendar.timezone, business: { ...company(), logo: "" }, client: { name: v.content.client_name, address: v.content.client_address ?? "" } });
const offerVersion = (number: number, content: Row, source: string, more: Row = {}): Row => {
  const v: Row = { number, status: "draft", content, answered_at: null, answer_name: "", answer_reason: "", ...more };
  v.total = source === "pdf" ? content.total : taxed(content).total;
  if (v.status !== "draft") v.sheet = { ...offerSheet(v, source), ...(more.day ? { date: more.day } : {}) };
  return v;
};
const offer = (id: string, client: number, title: string, status: string, days: number, more: Row = {}, content: Row = {}, source = "form"): Row => {
  const [client_name, client_email] = CLIENTS[client], lines = [WORK[client % 4], WORK[(client + 1) % 4]];
  const full = { title, client_name, client_email, expires_on: addDays(today, 14 - days), ...(source === "pdf" ? {} : { template: "simple", client_address: "Pune", tax_type: "tax", intro: "Thank you for asking us. Here is what we would do for you, and what it costs.", terms: "Half is due before we start, and half when you have the pictures.",
    items: lines.map(([description, quantity, unit_price]) => ({ description, quantity, unit_price, hsn: "", tax_rate: "" })) }), ...content };
  return { id, source, created_at: at(-days), invoice_problem: "", taken_down: false, versions: [offerVersion(1, full, source, { status, day: addDays(today, -days), ...more })], sends: status === "draft" ? [] : [send("proposal", title, id, client_email, at(-days, "10:15"), { version: 1 })] };
};
const offers: Row[] = [
  offer("o1", 3, "New menu pictures", "draft", 0, {}, { template: "letter" }),
  offer("o2", 0, "Wedding photography, two days", "sent", 2, {}, { template: "bold", items: [{ description: "Photography, two days", quantity: "2", unit_price: "18000.00", hsn: "", tax_rate: "" }, { description: "Printed album", quantity: "1", unit_price: "9500.00", hsn: "", tax_rate: "" }] }),
  offer("o3", 1, "Bakery shop pictures", "accepted", 9, { answered_at: at(-7, "17:40"), answer_name: "Bright Bakery" }),
  offer("o4", 2, "Family portraits", "declined", 12, { answered_at: at(-10, "09:05"), answer_reason: "We want to wait until the summer." }),
  offer("o5", 4, "Product pictures for a web shop", "sent", 30),
  offer("o6", 5, "Brand pictures for Lotus Events", "sent", 1, {}, { total: "84000.00" }, "pdf")];
const newestSent = (o: Row) => Math.max(0, ...o.versions.filter((v: Row) => v.status !== "draft").map((v: Row) => v.number));
const offerState = (o: Row, v: Row, closes = false) => closes && v.status !== "draft" && newestSent(o) > v.number ? "replaced" : v.status === "sent" && v.content.expires_on < today ? "expired" : v.status;
const shownVersion = (o: Row): Row => o.versions.find((v: Row) => v.status === "accepted") ?? o.versions[0];
const offerRow = (o: Row) => { const v = shownVersion(o); return { id: o.id, version: v.number, ...pick(v.content, "title", "client_name", "client_email", "expires_on"), total: v.total, currency: v.sheet?.currency ?? biz.currency, state: offerState(o, v), answered_at: v.answered_at, taken_down: o.taken_down }; };
const offerDraft = (id: string) => { const o = find(offers, id), v = o.versions[0]; if (v.status !== "draft") throw new DemoError("This version was already sent, so it cannot be changed. Make a new version instead.", 409); return [o, v]; };
const offerLink = (token: string): [Row, Row] => { const [id, n] = token.split("-"), o = find(offers, id), v = o.versions.find((x: Row) => String(x.number) === n); if (!v || v.status === "draft") throw new DemoError("This proposal is not available.", 404); return [o, v]; };
const PAPER = [{ width: 1240, height: 1754 }, { width: 1240, height: 1754 }]; // the sample's own two pages
function checkOffer(f: Row, source: string): Row {
  if (!f.title.trim()) throw new DemoError("Enter a title.");
  if (!f.client_name || !f.client_email) throw new DemoError("Enter the client’s name and email.");
  if (!f.expires_on || f.expires_on < today) throw new DemoError("Choose an expiry date from today on.");
  if (source === "form" && f.items.some((i: Row) => !i.description || lineTotal(i.quantity, i.unit_price) === null)) throw new DemoError("Each item needs a description, a quantity and a price.");
  if (source === "pdf" && !/^\d{1,9}(\.\d{1,2})?$/.test(f.total)) throw new DemoError("Enter the total, such as 2500.00.");
  return source === "pdf" ? { ...f, total: fromPaise(lineTotal("1", f.total)!) } : { ...f, tax_type: f.tax_type || biz.default_tax };
}
async function checkPdf(file: File) {
  if (file.size > 3 * 1024 * 1024) throw new DemoError("The PDF must be 3 MB or smaller.");
  if (!(await file.slice(0, 1024).text()).includes("%PDF-")) throw new DemoError("This file is not a PDF.");
}
/** The one draft invoice of an accepted proposal. */
function offerInvoice(o: Row): Row {
  const made = invoices.find((i) => i.proposal?.id === o.id);
  if (made) return made;
  const v = o.versions.find((x: Row) => x.status === "accepted"), c = v.content, common = { ...pick(c, "client_name", "client_email"), client_address: c.client_address ?? "", issue_date: today, due_date: null, notes: "" };
  const i = saveInvoice(o.source === "pdf" ? { ...common, items: [{ description: c.title, quantity: "1", unit_price: c.total, hsn: "", tax_rate: "" }] } : { ...common, ...pick(c, "items", "tax_type", "client_tax_id", "place_of_supply", "reverse_charge", "prices_include_tax") });
  return Object.assign(i, { proposal: { id: o.id, title: c.title, source: o.source }, check_tax: o.source === "pdf", prices_include_tax: o.source === "pdf" || i.prices_include_tax });
}
offerInvoice(offers[2]);

let stopAll = false;
const oldest = last; // emails with a later number were "sent" by the person trying the sample
const fresh = () => allSends().filter((x) => x.status === "accepted" && Number(x.id.slice(1)) > oldest).length;
const usage = () => { const n = fresh(); return { plan_name: "Growth", plan_ends_at: at(19), period_start: at(-11), period_end: at(19), plan_granted: 3000, plan_left: 2318 - n, extra_left: 500, held: 5, used: 677 + n, left: 2818 - n, percent: 19, warn: false }; };
const PLANS = { currency: "INR", plans: [{ code: "starter", name: "Starter", monthly_price: "249.00", monthly_emails: 1000 }, { code: "growth", name: "Growth", monthly_price: "599.00", monthly_emails: 3000 }, { code: "business", name: "Business", monthly_price: "1199.00", monthly_emails: 8000 }],
  yearly_months_charged: 10, extra: { price: "149.00", emails: 500 }, smtp_setup_price: "2999.00", limits: { new_account_daily_emails: 50, warn_percent: 80, bounce_pause_percent: 5, bounce_min_accepted: 40, csv_max_rows: 500, booking_notice_minutes: 120, booking_days_ahead: 60, booking_open_per_email: 3, invitation_max_emails: 500 } };
const pay = (id: string, business: string, plan: string, amount: string, days: number): Row => ({ id, business_id: "c1", business, kind: "plan", plan, interval: "monthly", amount, paid_on: addDays(today, -days), method: "UPI", reference: `SAMPLE${id}`, note: "" });
const payments = [pay("p1", "Example Studio", "growth", "599.00", 11), pay("p2", "Bright Bakery", "starter", "249.00", 14), pay("p3", "Lotus Events", "business", "1199.00", 20)];
const customers: Row[] = [["c1", "Example Studio", "Growth", "active", 10], ["c2", "Bright Bakery", "Starter", "active", 50], ["c3", "Lotus Events", "Business", "active", 400], ["c4", "Old Market Traders", null, "suspended", 50]].map(([id, name, plan, status, daily_limit]) => ({ id, name, email: `owner@${String(name).toLowerCase().replace(/\W/g, "")}.example`, status, daily_limit, signed_up: true, plan, plan_ends_at: plan ? at(19) : null, created_at: at(-60) }));
const applications: Row[] = [
  { id: "n1", business_name: "Sunrise Yoga", contact_name: "Ritu", email: "ritu@example.org", phone: "+91 90000 00021", city: "Nashik", website: "", about: "Yoga classes. We want to send class bookings and monthly invoices.", email_provider: "Gmail", plan_code: "starter", gst_registered: false, status: "new", notes: "", business_id: null, created_at: at(-1, "09:40") },
  { id: "n2", business_name: "Kite Tutors", contact_name: "Arjun", email: "arjun@example.org", phone: "+91 90000 00022", city: "Pune", website: "", about: "Home tuition for school students.", email_provider: "Zoho", plan_code: "", gst_registered: true, status: "contacted", notes: "Registered for GST. Wants CGST and SGST on invoices.", business_id: null, created_at: at(-4, "16:15") }];
const reports: Row[] = [{ id: "r1", page_url: "https://dakflow.example/v/sample", reason: "spam", details: "I do not know this business.", reporter_email: "", status: "open", at: at(-1, "20:05"), business_id: "c3", business: "Lotus Events", page_kind: "invitation", taken_down: false, take_down_url: "/admin/pages/invitation/r1/take-down" }];

const past = (r: Row) => r.starts_at <= new Date().toISOString();
const totals = (e: Row) => { const n = (a: string) => e.guests.filter((g: Row) => g.answer === a); return { yes: n("yes").length, maybe: n("maybe").length, no: n("no").length, coming: n("yes").reduce((a: number, g: Row) => a + g.guests, 0) }; };
const invoiceRow = (i: Row) => pick(i, "id", "number", "status", "payment_status", "client_name", "client_email", "issue_date", "due_date", "total", "currency", "taken_down");
const apptRow = (a: Row) => ({ ...pick(a, "id", "service", "starts_at", "ends_at", "status", "client_name", "client_email", "client_phone", "source", "requested_start", "email_problem", "taken_down"), past: past(a) });
const eventRow = (e: Row) => ({ ...pick(e, "id", "title", "starts_at", "place", "rsvp_open", "taken_down"), past: past(e), totals: totals(e) });
const list = (rows: Row[]) => ({ rows, more: false });
const allSends = () => [...invoices, ...appointments, ...offers].flatMap((x) => x.sends as Row[]).concat(invitations.flatMap((e) => [...e.problems, ...(e.log ?? [])])).sort((a, b) => b.at.localeCompare(a.at));
const matches = (r: Row, q: string, ...keys: string[]) => !q || keys.some((k) => String(r[k]).toLowerCase().includes(q.toLowerCase()));

/** Free times worked out the same way as on the server, so the booking page can be tried. */
function free(minutes: number, first: string, days: number) {
  const out: Record<string, string[]> = {};
  for (let n = 0; n < days; n++) {
    const day = addDays(first, n), week = (new Date(day + "T00:00:00Z").getUTCDay() + 6) % 7, times: string[] = [];
    if (calendar.blocked.some((b: Row) => b.day === day)) continue;
    for (const [from, to] of calendar.hours[week]) for (let t = local(`${day}T${from}`); plus(t, minutes) <= local(`${day}T${to}`); t = plus(t, 30))
      if (Date.parse(t) > Date.now() + 72e5 && !appointments.some((a) => a.status !== "cancelled" && a.starts_at < plus(t, minutes) && a.ends_at > t)) times.push(t);
    if (times.length) out[day] = times;
  }
  return out;
}
function book(f: Row, source: string) {
  const s = calendar.services.find((x: Row) => x.id === f.service_id), start = local(f.start);
  if (!f.client_name || !f.client_email) throw new DemoError("Enter a name and an email address.");
  if (appointments.some((a) => a.status !== "cancelled" && a.starts_at < plus(start, s.minutes) && a.ends_at > start)) throw new DemoError("That time was just taken. Choose another time.", 409);
  const a = appointment(newId(), 0, calendar.services.indexOf(s), start, { ...pick(f, "client_name", "client_email"), client_phone: f.client_phone ?? "", note: f.note ?? "", source });
  if (f.proposal) { const [o, v] = offerLink(f.proposal); a.proposal = { id: o.id, title: v.content.title, source: o.source }; }
  a.sends.forEach((x: Row) => { x.to = f.client_email; if (x.kind === "booking") x.at = new Date().toISOString(); });
  a.sends = a.sends.filter((x: Row) => x.kind !== "reminder" || x.status === "queued"); // too late for a reminder
  appointments.push(a);
  return a;
}
const move = (a: Row, start: string) => { Object.assign(a, { starts_at: start, ends_at: plus(start, a.minutes), requested_start: null, status: "booked" }); a.sends.unshift(send("change", a.service, a.id, a.client_email, new Date().toISOString())); };

// --- CSV files are really read, with simpler checks than on the server.
const FIELDS: Record<string, [string, string, boolean, RegExp][]> = {
  "/csv": [["client_name", "Client name", true, /name|client|customer/i], ["client_email", "Client email", true, /mail/i], ["description", "Description", true, /desc|item|work|service|product/i], ["quantity", "Quantity", false, /qty|quantity/i], ["unit_price", "Price", true, /^(?!.*(tax|gst|vat|include)).*(price|rate|amount)/i],
    ["tax_rate", "Tax rate (%)", false, /^(tax|gst|vat)( rate)?( ?\(?%\)?)?$/i], ["cgst", "CGST (%)", false, /cgst/i], ["sgst", "SGST (%)", false, /sgst/i], ["igst", "IGST (%)", false, /igst/i], ["prices_include_tax", "Prices include tax", false, /include/i],
    ["client_tax_id", "Client tax number", false, /gstin|tax number|gst n|vat n/i], ["place_of_supply", "Place of supply", false, /supply|state/i], ["hsn", "HSN/SAC", false, /hsn|sac/i], ["reverse_charge", "Reverse charge", false, /reverse/i]],
  "/appointments/csv": [["client_name", "Client name", true, /name|client|customer/i], ["client_email", "Client email", true, /mail/i], ["service", "Service", true, /service|treatment|type/i], ["date", "Date", true, /date|day/i], ["time", "Time", true, /time/i]] };
function table(text: string): string[][] {
  const rows: string[][] = [[]]; let cell = "", quoted = false;
  const first = text.split("\n")[0], comma = first.split(";").length > first.split(",").length ? ";" : ",";
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) { if (c !== '"') cell += c; else if (text[i + 1] === '"') { cell += c; i++; } else quoted = false; }
    else if (c === '"') quoted = true;
    else if (c === comma || c === "\n") { rows.at(-1)!.push(cell.trim()); cell = ""; if (c === "\n") rows.push([]); }
    else if (c !== "\r") cell += c;
  }
  rows.at(-1)!.push(cell.trim());
  return rows.filter((x) => x.some(Boolean));
}
async function readCsv(kind: string, form: FormData) {
  const content = (await (form.get("file") as File).text()).replace(/^\ufeff/, ""), [headers, ...rows] = table(content);
  if (!rows.length) throw new DemoError("The file needs a row of column names and at least one row below it.");
  const mapping: Record<string, string> = {};
  for (const [field, , , looks] of [...FIELDS[kind]].sort((x) => x[0] === "client_name" ? 1 : -1)) { const h = headers.find((x) => looks.test(x) && !Object.values(mapping).includes(x)); if (h) mapping[field] = h; }
  return { content, headers, rows: rows.length, sample: rows.slice(0, 3).map((x) => Object.fromEntries(headers.map((h, n) => [h, x[n] ?? ""]))), mapping, fields: FIELDS[kind].map(([name, label, required], n) => ({ name, label, required, tax: kind === "/csv" && n > 4 })) };
}
function checkCsv(kind: string, b: any): Row[] {
  const [headers, ...rows] = table(b.content), missing = FIELDS[kind].filter((f) => f[2] && !b.mapping[f[0]]).map((f) => f[1]);
  if (missing.length) throw new DemoError(`Choose a column for: ${missing.join(", ")}.`);
  const taken: [string, string, number][] = [];
  return rows.map((x, n) => {
    const v: Row = Object.fromEntries(FIELDS[kind].map(([f]) => [f, x[headers.indexOf(b.mapping[f])] ?? ""])), row = n + 2, errors = FIELDS[kind].filter((f) => f[2] && !v[f[0]]).map((f) => `${f[1]} is empty.`);
    if (v.client_email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v.client_email)) errors.push("Client email is not a valid email address.");
    if (kind === "/csv") {
      const quantity = v.quantity || "1", unit_price = v.unit_price.replace(/[₹,\s]/g, ""), amount = lineTotal(quantity, unit_price);
      if (amount === null && v.unit_price) errors.push("Quantity or price is not a plain number.");
      const bare = (k: string) => v[k].replace(/\s*%$/, ""), split = !!(bare("cgst") || bare("sgst") || bare("igst")), yes = (k: string) => /^(y|yes|true|1)$/i.test(v[k]);
      if (split && bare("cgst") !== bare("sgst")) errors.push("CGST and SGST must have the same rate.");
      const whole = ["cgst", "sgst", "igst"].reduce((a, k) => a + (rate(v[k]) ?? 200000n), 0n), place = v.place_of_supply, tax_type = split ? "gst" : biz.default_tax;
      const code = STATES[place.padStart(2, "0")] ? place.padStart(2, "0") : Object.keys(STATES).find((c) => STATES[c].toLowerCase() === place.toLowerCase()) ?? "";
      if (place && !code && tax_type === "gst") errors.push(`Place of supply “${place}” is not a state or union territory of India.`);
      const form = { client_name: v.client_name, client_email: v.client_email, client_address: "", notes: "", issue_date: today, due_date: null, tax_type, client_tax_id: v.client_tax_id, reverse_charge: yes("reverse_charge"), prices_include_tax: yes("prices_include_tax"),
        place_of_supply: code || (split && bare("cgst") && !v.client_tax_id ? biz.state_code : ""), items: [{ description: v.description, quantity, unit_price, hsn: v.hsn, tax_rate: split ? (Number(whole) / 1000).toString() : bare("tax_rate") }] };
      let total = fromPaise(amount ?? 0n);
      if (!errors.length) try { total = taxed(form).total; } catch (e) { errors.push((e as Error).message); }
      return { ...v, row, errors, quantity, unit_price, issue_date: today, due_date: null, tax_rate: form.items[0].tax_rate || "0", total, form, blocked: false };
    }
    const s = calendar.services.find((y: Row) => y.active && y.name.toLowerCase() === v.service.toLowerCase()), d = v.date.match(/^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/), t = v.time.match(/^(\d{1,2})[:.]?(\d{2})?\s*(am|pm)?$/i), warnings: string[] = [];
    if (v.service && !s) errors.push(`There is no service called “${v.service}”.`);
    const day = d ? `${d[3]}-${d[2].padStart(2, "0")}-${d[1].padStart(2, "0")}` : v.date, hour = t ? (Number(t[1]) % (t[3] ? 12 : 24)) + (/pm/i.test(t[3] ?? "") ? 12 : 0) : 0;
    const start = t && !Number.isNaN(Date.parse(day)) ? local(`${day}T${String(hour).padStart(2, "0")}:${t[2] ?? "00"}`) : null;
    if (v.date && v.time && !start) errors.push("Write the date like 31/01/2027 and the time like 14:30 or 2:30 PM.");
    if (start && s && !errors.length) {
      const end = plus(start, s.minutes), other = taken.find((y) => y[0] < end && y[1] > start);
      if (Date.parse(start) < Date.now()) errors.push("The time is in the past.");
      if (appointments.some((a) => a.status !== "cancelled" && a.starts_at < end && a.ends_at > start)) errors.push("Clashes with an appointment in your calendar.");
      if (other) errors.push(`Clashes with row ${other[2]} in this file.`);
      if (!errors.length) { taken.push([start, end, row]); if (!Object.values(free(s.minutes, day, 1)).flat().includes(start)) warnings.push("Outside your working hours."); }
    }
    return { ...v, row, errors, warnings, start, service_id: s?.id };
  });
}
/** Keeps an uploaded picture in this browser, made small enough to fit. */
async function savePicture(path: string, form: FormData) {
  const image = await createImageBitmap(form.get("file") as File).catch(() => { throw new DemoError("Use a PNG, JPG or WebP picture."); });
  const scale = Math.min(1, 1000 / Math.max(image.width, image.height)), c = document.createElement("canvas");
  c.width = image.width * scale; c.height = image.height * scale;
  const x = c.getContext("2d")!; x.fillStyle = "#fff"; x.fillRect(0, 0, c.width, c.height); x.drawImage(image, 0, 0, c.width, c.height);
  try { localStorage.setItem(pictureKey(path), c.toDataURL("image/jpeg", 0.8)); } catch { throw new DemoError("This browser has no room for the picture."); }
}

function takePayment(c: Row, b: Row) {
  const plan = PLANS.plans.find((x) => x.code === b.plan_code);
  if (b.kind === "plan" && !plan) throw new DemoError("Choose a plan, and monthly or yearly.");
  if (!/^\d+(\.\d{1,2})?$/.test(b.amount)) throw new DemoError("Enter the amount received.");
  if (!b.reference) throw new DemoError("Enter the payment reference.");
  payments.unshift({ ...pick(b, "kind", "paid_on", "method", "reference", "note"), id: newId(), business_id: c.id, business: c.name, plan: b.kind === "plan" ? b.plan_code : "", interval: b.kind === "plan" ? b.interval : "", amount: b.amount.includes(".") ? b.amount : `${b.amount}.00` });
  if (plan && b.kind === "plan" && (b.start === "now" || !c.plan)) Object.assign(c, { plan: plan.name, plan_ends_at: at(b.interval === "yearly" ? 365 : 30) });
}

const GET: [RegExp, (m: string[], q: URLSearchParams) => any][] = [
  [/^\/me$/, () => ({ business: biz.name, status: "active", email: "owner@example.com", test_mail: false })],
  [/^\/dashboard$/, () => {
    const coming = appointments.filter((a) => !past(a) && a.status !== "cancelled").sort((a, b) => a.starts_at.localeCompare(b.starts_at)), unpaid = invoices.filter((i) => i.status === "sent" && i.payment_status === "unpaid");
    return { missed_reminders: coming.flatMap((a) => a.sends.filter((x: Row) => x.kind === "reminder" && x.status === "failed").map((x: Row) => ({ id: a.id, client: a.client_name, phone: a.client_phone, starts_at: a.starts_at, why: x.response }))),
      time_requests: coming.filter((a) => a.requested_start).length, coming: coming.slice(0, 5).map((a) => pick(a, "id", "service", "client_name", "starts_at", "status")), timezone: calendar.timezone, unclear: allSends().filter((x) => x.status === "unknown").length,
      usage: usage(), unpaid: unpaid.length, unpaid_totals: [...new Set(unpaid.map((i) => i.currency))].map((currency) => ({ currency, total: sum(unpaid.filter((i) => i.currency === currency)) })), counts: invoices.reduce<Row>((a, i) => ({ ...a, [i.status]: (a[i.status] ?? 0) + 1 }), {}), smtp_ready: true, smtp_count: 1, smtp_problem: null, paused_batches: 0, details_ready: true, daily_limit: 10, sent_today: 6, recent: invoices.slice(0, 6).map(invoiceRow) };
  }],
  [/^\/usage$/, () => ({ usage: usage(), more: false, history: [...allSends().slice(0, 12).map((x, n) => ({ id: n + 2, at: x.at, kind: x.status === "queued" ? "hold" : x.status === "failed" ? "release" : "deduct", available: x.status === "queued" ? -1 : x.status === "failed" ? 1 : 0, held: 0, used: 0, note: "", about: x.about })), { id: 1, at: at(-11), kind: "grant", available: 3000, held: 0, used: 0, note: "Growth plan, month 1", about: null }], payments: [payments[0]] })],
  [/^\/settings$/, () => ({ ...biz, gst_rates: GST_RATES, currencies: CURRENCIES, tax_year: taxYear(today) })], [/^\/smtp$/, () => smtp],
  [/^\/emails$/, (_, q) => { const s = q.get("status"); return { ...list(allSends().filter((x) => !s || (s === "bounced" ? x.bounced_at : x.status === s))), batches: [] }; }],
  [/^\/invoices$/, (_, q) => { const s = q.get("status"); return list(invoices.filter((i) => matches(i, q.get("q") ?? "", "number", "client_name", "client_email") && (!s || i.status === s || (i.payment_status === s && i.status !== "draft"))).map(invoiceRow)); }],
  [/^\/invoices\/([^/]+)$/, ([, id]) => { const i = find(invoices, id); return { ...i, url: ["draft", "failed"].includes(i.status) ? null : link(`/i/${i.id}`), can_edit: ["draft", "failed"].includes(i.status), can_delete: !i.sends.length }; }],
  [/^\/proposals$/, (_, q) => list(offers.map(offerRow).filter((r) => matches(r, q.get("q") ?? "", "title", "client_name", "client_email") && (!q.get("status") || r.state === q.get("status"))))],
  [/^\/proposals\/([^/]+)$/, ([, id]) => { const o = find(offers, id), v = shownVersion(o), row = offerRow(o), state = row.state, inv = invoices.find((i) => i.proposal?.id === id);
    return { ...row, source: o.source, content: v.content, sheet: v.sheet ?? offerSheet(v, o.source), problem: "", pages: o.source === "pdf" ? PAPER : [], can_edit: state === "draft", can_send: state === "draft" || state === "sent", can_version: !["draft", "accepted"].includes(state),
      can_delete: state === "draft" && !o.sends.some((x: Row) => x.version === v.number), ...pick(v, "answer_name", "answer_reason"), url: ["sent", "accepted"].includes(state) ? link(`/p/${id}-${v.number}`) : null,
      versions: o.versions.map((x: Row) => ({ ...pick(x, "number", "total", "answered_at", "answer_name", "answer_reason"), state: offerState(o, x, true) })), invoice: inv ? { ...pick(inv, "id", "number", "status"), check_tax: !!inv.check_tax } : null, invoice_problem: o.invoice_problem,
      appointments: appointments.filter((a) => a.proposal?.id === id).map((a) => pick(a, "id", "service", "starts_at", "status")), timezone: calendar.timezone, sends: o.sends, blocked: null }; }],
  [/^\/public\/proposals\/([^/]+)$/, ([, token]) => { const [o, v] = offerLink(token), state = offerState(o, v, true);
    if (state === "replaced") return { state, business: company() };
    return { state, source: o.source, sheet: v.sheet, pages: o.source === "pdf" ? PAPER : [], can_answer: state === "sent", answered_at: v.answered_at, booking: ["sent", "accepted"].includes(state) && calendar.enabled && calendar.services.some((s: Row) => s.active) ? `/b/sample?proposal=${token}` : null }; }],
  [/^\/calendar$/, () => ({ ...calendar, url: link("/b/sample") })],
  [/^\/appointments$/, (_, q) => { const v = q.get("view"); return { ...list(appointments.filter((a) => matches(a, q.get("q") ?? "", "client_name", "client_email", "client_phone") && (v === "past" ? past(a) : v === "cancelled" ? a.status === "cancelled" : !past(a) && a.status !== "cancelled" && (v !== "requests" || a.requested_start))).sort((a, b) => a.starts_at.localeCompare(b.starts_at)).map(apptRow)), timezone: calendar.timezone, has_services: true }; }],
  [/^\/appointments\/times$/, (_, q) => ({ times: free(find(calendar.services, q.get("service_id")!).minutes, q.get("day")!, 1)[q.get("day")!] ?? [] })],
  [/^\/appointments\/([^/]+)$/, ([, id]) => { const a = find(appointments, id); return { ...a, past: past(a), url: link(`/a/${a.id}`), timezone: calendar.timezone }; }],
  [/^\/invitations$/, () => list(invitations.map(eventRow))],
  [/^\/invitations\/([^/]+)$/, ([, id]) => { const e = find(invitations, id); return { ...eventRow(e), ...pick(e, "message", "has_image", "emails", "problems"), url: link(`/v/${e.id}`) }; }],
  [/^\/invitations\/([^/]+)\/guests$/, ([, id], q) => { const e = find(invitations, id); return { title: e.title, totals: totals(e), ...list(e.guests.filter((g: Row) => !q.get("answer") || g.answer === q.get("answer"))) }; }],
  [/^\/public\/site$/, () => ({ legal_name: "", legal_address: "", support_email: "support@example.com", support_phone: "", plans: PLANS })],
  [/^\/public\/invoices\/(.+)$/, ([, id]) => { const i = find(invoices, id); return { ...pick(i, "number", "issue_date", "due_date", "notes", "total", "items", "currency", "tax"), client: { name: i.client_name, email: i.client_email, address: i.client_address }, business: { ...company(), upi_id: "", payment_link: biz.payment_link, logo: biz.has_logo ? localStorage.getItem(pictureKey("logo")) ?? "" : "" }, paid: i.payment_status === "paid", upi_url: "", upi_qr: "" }; }],
  [/^\/public\/appointments\/([^/]+)$/, ([, id]) => { const a = find(appointments, id); return { business: company(), timezone: calendar.timezone, ...pick(a, "service", "starts_at", "ends_at", "status", "requested_start"), past: past(a) }; }],
  [/^\/public\/appointments\/([^/]+)\/times$/, ([, id], q) => ({ days: free(find(appointments, id).minutes, q.get("first") ?? today, 7) })],
  [/^\/public\/booking\/([^/]+)$/, (_, q) => ({ proposal: q.get("proposal") ? pick(offerLink(q.get("proposal")!)[1].content, "title", "client_name") : null, business: company(), timezone: calendar.timezone, open: calendar.enabled, captcha_key: "", days_ahead: 60, services: calendar.services.filter((s: Row) => s.active).map((s: Row) => pick(s, "id", "name", "minutes")) })],
  [/^\/public\/booking\/([^/]+)\/times$/, (_, q) => ({ days: free(find(calendar.services, q.get("service_id")!).minutes, q.get("first") ?? today, 7) })],
  [/^\/public\/invitations\/([^/]+)$/, ([, id]) => { const e = find(invitations, id); return { ...pick(e, "title", "starts_at", "place", "message", "has_image"), host: biz.name, past: past(e), open: e.rsvp_open && !past(e) }; }],
  [/^\/public\/opt-out\//, () => ({ email: "client@example.org", business: biz.name })],
  [/^\/admin\/auth\/me$/, () => ({ email: "admin@example.com", two_step_done: true, needs_setup: false })],
  [/^\/admin\/dashboard$/, () => ({ stop_all: stopAll, new_applications: applications.filter((a) => a.status === "new").length, customers: customers.filter((c) => c.status === "active").length, open_reports: reports.filter((r) => r.status === "open").length, accepted_today: 143, waiting: 12, unknown: 1, paused_batches: 1, failed_accounts: 1, failed_checks: 0, check_inbox_ready: true })],
  [/^\/admin\/customers$/, (_, q) => list(customers.filter((c) => matches(c, q.get("q") ?? "", "name", "email") && (!q.get("status") || c.status === q.get("status"))))],
  [/^\/admin\/customers\/([^/]+)$/, ([, id]) => { const c = find(customers, id); return { ...pick(c, "id", "name", "email", "status", "daily_limit", "signed_up", "created_at"), fixed_limit: c.fixed_limit ?? null, contact_name: "Sample Owner", phone: biz.phone, address: biz.address, login_email: c.email, usage: c.plan ? { ...usage(), plan_name: c.plan } : { ...usage(), plan_name: null }, sent_today: 6, needed_per_day: 100, upcoming: [], accounts: smtp.map((a) => pick(a, "id", "label", "from_email", "host", "status", "spf", "dkim", "dmarc", "today_limit")), payments: payments.filter((p) => p.business === c.name) }; }],
  [/^\/admin\/applications\/([^/]+)$/, ([, id]) => find(applications, id)],
  [/^\/admin\/applications$/, (_, q) => list(applications.filter((a) => !q.get("status") || a.status === q.get("status")))], [/^\/admin\/payments$/, () => list(payments)],
  [/^\/admin\/sending-health$/, () => ({ businesses: customers.slice(0, 3).map((c, n) => ({ ...pick(c, "id", "name", "daily_limit", "status"), today: [6, 31, 106][n], waiting: [5, 7, 0][n], accepted: [677, 212, 2904][n], failed: [2, 1, 9][n], unknown: [1, 0, 0][n], bounced: [1, 0, 171][n] })), paused: [], accounts: [] })],
  [/^\/admin\/abuse$/, (_, q) => list(reports.filter((r) => r.status === (q.get("status") || "open")))],
  [/^\/admin\/activity$/, () => list([["admin", "Admin signed in", "", null], ["visitor", "Abuse reported", "spam", "Lotus Events"], ["visitor", "Application received", "Sunrise Yoga", null], ["customer", "Emails queued", "1 invoices", "Example Studio"], ["admin", "Payment recorded", "Growth", "Example Studio"]].map(([actor, action, detail, business], n) => ({ id: 9 - n, at: at(-n, "12:30"), actor, action, detail, business, business_id: business ? "c1" : null })))],
];

const done = { ok: true };
const POST: [RegExp, (m: string[], b: any) => any][] = [
  [/^POST \/admin\/auth\/login$/, () => ({ needs_setup: false })],
  [/^POST \/invoices$/, (_, b) => ({ id: saveInvoice(b.invoice).id })],
  [/^PUT \/invoices\/(.+)$/, ([, id], b) => { saveInvoice(b, find(invoices, id)); return done; }],
  [/^DELETE \/invoices\/(.+)$/, ([, id]) => { invoices.splice(invoices.indexOf(find(invoices, id)), 1); return done; }],
  [/^POST \/invoices\/(.+)\/tax-checked$/, ([, id]) => { find(invoices, id).check_tax = false; return done; }],
  [/^POST \/proposals$/, (_, b) => { const o: Row = { id: newId(), source: "form", created_at: new Date().toISOString(), invoice_problem: "", taken_down: false, sends: [], versions: [offerVersion(1, checkOffer(b.proposal, "form"), "form")] }; offers.unshift(o); return { id: o.id }; }],
  [/^POST \/proposals\/upload$/, async (_, b) => { const f = checkOffer(JSON.parse(b.get("proposal")), "pdf"); await checkPdf(b.get("file")); const o: Row = { id: newId(), source: "pdf", created_at: new Date().toISOString(), invoice_problem: "", taken_down: false, sends: [], versions: [offerVersion(1, f, "pdf")] }; offers.unshift(o); return { id: o.id }; }],
  [/^POST \/proposals\/(.+)\/file$/, async ([, id], b) => { offerDraft(id); await checkPdf(b.get("file")); return done; }],
  [/^PUT \/proposals\/(.+)$/, ([, id], b) => { const [o, v] = offerDraft(id); Object.assign(v, offerVersion(v.number, checkOffer(b, o.source), o.source)); return done; }],
  [/^DELETE \/proposals\/(.+)$/, ([, id]) => { const [o] = offerDraft(id); o.versions.shift(); const gone = !o.versions.length; if (gone) offers.splice(offers.indexOf(o), 1); return { gone }; }],
  [/^POST \/proposals\/(.+)\/versions$/, ([, id]) => { const o = find(offers, id), v = o.versions[0]; if (v.status !== "draft") o.versions.unshift(offerVersion(v.number + 1, { ...v.content, expires_on: v.content.expires_on < today ? today : v.content.expires_on }, o.source)); return done; }],
  [/^POST \/proposals\/(.+)\/send$/, ([, id]) => { const o = find(offers, id), v = o.versions[0]; if (v.status === "draft") { checkOffer(v.content, o.source); v.status = "sent"; v.sheet = offerSheet(v, o.source); }
    o.sends.unshift(send("proposal", v.content.title, o.id, v.content.client_email, new Date().toISOString(), { version: v.number, response: "Sample only. No email was sent." })); return { batch_id: "b1" }; }],
  [/^POST \/proposals\/(.+)\/invoice$/, ([, id]) => ({ id: offerInvoice(find(offers, id)).id })],
  [/^POST \/public\/proposals\/(.+)$/, ([, token], b) => { const [o, v] = offerLink(token), state = offerState(o, v, true), to = b.answer === "accept" ? "accepted" : "declined";
    if (state === to) return done;
    if (state !== "sent") throw new DemoError("This proposal can no longer be answered.", 409);
    if (to === "accepted" && !b.name.trim()) throw new DemoError("Type your name to accept.");
    if (to === "accepted" && !b.confirmed) throw new DemoError("Tick the box to confirm that you accept.");
    Object.assign(v, { status: to, answered_at: new Date().toISOString(), answer_name: to === "accepted" ? b.name.trim() : "", answer_reason: to === "declined" ? b.reason.trim() : "" });
    if (to === "accepted") try { offerInvoice(o); } catch (e) { o.invoice_problem = (e as Error).message; }
    return done; }],
  [/^POST \/invoices\/send$/, (_, b) => { for (const id of b.invoice_ids) { const i = find(invoices, id); i.status = "sent"; i.sends.unshift(send("invoice", i.number, i.id, i.client_email, new Date().toISOString(), { response: "Sample only. No email was sent." })); } return { queued: b.invoice_ids.length }; }],
  [/^POST \/invoices\/(.+)\/paid$/, ([, id], b) => { Object.assign(find(invoices, id), { payment_status: b.paid ? "paid" : "unpaid", paid_on: b.paid ? today : null }); return done; }],
  [/^POST (\/csv|\/appointments\/csv)\/read$/, ([, k], b) => readCsv(k, b)],
  [/^POST (\/csv|\/appointments\/csv)\/preview$/, ([, k], b) => { const rows = checkCsv(k, b); return { rows, currency: biz.currency, total: sum(rows.filter((r) => !r.errors.length && r.total)), timezone: calendar.timezone }; }],
  [/^POST \/csv\/create$/, (_, b) => ({ ids: checkCsv("/csv", b).filter((r) => !r.errors.length).map((r) => saveInvoice(r.form).id) })],
  [/^POST \/appointments\/csv\/create$/, (_, b) => { const good = checkCsv("/appointments/csv", b).filter((r) => !r.errors.length); good.forEach((r) => book(r, "csv")); return { booked: good.length }; }],
  [/^POST \/emails\/(.+)\/(resolve|cancel)$/, ([, id, what], b) => { const x = allSends().find((s) => s.id === id)!; Object.assign(x, what === "cancel" ? { status: "cancelled", response: "Cancelled by you", not_before: null } : { status: b.was_sent ? "accepted" : "failed", response: b.was_sent ? "Marked as sent by you" : "Marked as not sent by you" }); const i = invoices.find((v) => v.sends.includes(x)); if (i) i.status = x.status === "accepted" ? "sent" : "failed"; return done; }],
  [/^PUT \/settings$/, (_, b) => {
    const gstin = b.gstin.trim().toUpperCase(), wrong = gstin && gstinProblem(gstin, "GSTIN");
    if (wrong) throw new DemoError(wrong);
    if (b.default_tax === "gst" && !gstin) throw new DemoError("Only a business with a GSTIN can charge GST. Add your GSTIN first.");
    return Object.assign(biz, b, { gstin, state_code: gstin.slice(0, 2) || b.state_code, tax_name: b.tax_name.trim() || "Tax" }); }], [/^PUT \/calendar$/, (_, b) => Object.assign(calendar, b)],
  [/^POST \/services$/, (_, b) => { calendar.services.push({ id: newId(), ...b, active: true }); return done; }], [/^PUT \/services\/(.+)$/, ([, id], b) => Object.assign(find(calendar.services, id), b)],
  [/^POST \/blocked-dates$/, (_, b) => { for (let d = b.first; d <= (b.last || b.first); d = addDays(d, 1)) if (!calendar.blocked.some((x: Row) => x.day === d)) calendar.blocked.push({ day: d, note: b.note }); return { already_booked: 0 }; }],
  [/^DELETE \/blocked-dates\/(.+)$/, ([, d]) => { calendar.blocked = calendar.blocked.filter((b: Row) => b.day !== d); return done; }],
  [/^POST \/appointments$/, (_, b) => ({ id: book(b, "form").id })],
  [/^POST \/appointments\/(.+)\/cancel$/, ([, id]) => { const a = find(appointments, id); Object.assign(a, { status: "cancelled", requested_start: null }); a.sends.forEach((x: Row) => { if (x.status === "queued") Object.assign(x, { status: "cancelled", response: "The appointment was cancelled", not_before: null }); }); return done; }],
  [/^POST \/appointments\/(.+)\/move$/, ([, id], b) => { move(find(appointments, id), local(b.start)); return done; }],
  [/^POST \/appointments\/(.+)\/request$/, ([, id], b) => { const a = find(appointments, id); b.accept ? move(a, a.requested_start) : (a.requested_start = null); return done; }],
  [/^POST \/public\/booking\//, (_, b) => { const a = book(b, "link"); return { token: a.id, emailed: true }; }],
  [/^POST \/public\/appointments\/(.+)$/, ([, id], b) => Object.assign(find(appointments, id), b.action === "confirm" ? { status: "confirmed" } : b.action === "cancel" ? { status: "cancelled" } : { requested_start: b.start })],
  [/^POST \/invitations$/, (_, b) => { const f = b.invitation; if (!f.title || !f.place) throw new DemoError("Enter a title and a place."); const e = { ...f, starts_at: local(f.starts_at), id: newId(), rsvp_open: true, taken_down: false, has_image: false, guests: [], emails: {}, problems: [] }; invitations.unshift(e); return { id: e.id }; }],
  [/^PUT \/invitations\/(.+)$/, ([, id], b) => Object.assign(find(invitations, id), b, { starts_at: local(b.starts_at) })],
  [/^(POST|DELETE) \/invitations\/(.+)\/image$/, async ([, m, id], b) => { if (m === "POST") await savePicture(`/invitations/${id}`, b); return Object.assign(find(invitations, id), { has_image: m === "POST" }); }],
  [/^(POST|DELETE) \/settings\/logo$/, async ([, m], b) => { if (m === "POST") await savePicture("logo", b); return Object.assign(biz, { has_logo: m === "POST" }); }],
  [/^POST \/invitations\/(.+)\/rsvp$/, ([, id], b) => Object.assign(find(invitations, id), { rsvp_open: b.open })],
  [/^POST \/invitations\/(.+)\/send$/, ([, id], b) => { const e = find(invitations, id), all: string[] = [...new Set<string>(b.emails.toLowerCase().split(/[\s,;]+/).filter(Boolean))];
    const wrong = all.find((x) => !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(x)); if (!all.length || wrong) throw new DemoError(wrong ? `“${wrong}” is not a valid email address.` : "Enter at least one email address.");
    const fresh = all.filter((x) => !(e.log ?? []).some((y: Row) => y.to === x));
    e.log = [...fresh.map((to) => send("invitation", e.title, e.id, to, new Date().toISOString(), { response: "Sample only. No email was sent." })), ...(e.log ?? [])];
    e.emails.accepted = (e.emails.accepted ?? 0) + fresh.length; return { queued: fresh.length, already: all.length - fresh.length, blocked: 0 }; }],
  [/^DELETE \/invitations\/(.+)\/guests\/(.+)$/, ([, id, g]) => { const e = find(invitations, id); e.guests = e.guests.filter((x: Row) => x.id !== g); return done; }],
  [/^POST \/public\/invitations\/(.+)\/rsvp$/, ([, id], b) => { if (!b.name || !b.contact) throw new DemoError("Enter your name and your phone or email."); const e = find(invitations, id), guest = { id: newId(), name: b.name, contact: b.contact, answer: b.answer, guests: b.answer === "no" ? 0 : b.guests || 1, at: new Date().toISOString() }; e.guests = [guest, ...e.guests.filter((g: Row) => g.contact !== b.contact)]; return done; }],
  [/^POST \/public\/applications$/, (_, b) => { if (!b.business_name || !b.email) throw new DemoError("Enter your business name and email."); applications.unshift({ notes: "", ...b, id: newId(), status: "new", business_id: null, created_at: new Date().toISOString() }); return done; }],
  [/^POST \/public\/abuse$/, (_, b) => { const id = newId(); reports.unshift({ ...b, id, reporter_email: b.reporter_email ?? "", status: "open", at: new Date().toISOString(), business_id: null, business: null, page_kind: "", taken_down: false, take_down_url: null }); return done; }],
  [/^POST \/smtp$/, (_, b) => { const { password, imap_password, ...rest } = b, id = newId(); smtp.push({ ...smtp[0], ...rest, id, sent_today: 0, waiting: 0 }); return { id }; }],
  [/^PUT \/smtp\/(.+)$/, ([, id], b) => { const { password, imap_password, ...rest } = b; return Object.assign(find(smtp, id), rest); }], [/^POST \/smtp\/(.+)\/test$/, ([, id]) => find(smtp, id)],
  [/^DELETE \/smtp\/(.+)$/, ([, id]) => { smtp.splice(smtp.indexOf(find(smtp, id)), 1); return done; }],
  [/^POST \/admin\/stop-all$/, (_, b) => { stopAll = b.on; return done; }],
  [/^POST \/admin\/customers$/, (_, b) => { if (!b.name || !b.email) throw new DemoError("Enter the business name and email."); const c: Row = { ...customers[0], id: newId(), name: b.name, email: b.email, signed_up: false, plan: null, plan_ends_at: null, status: "active", daily_limit: 10, created_at: new Date().toISOString() }; takePayment(c, { ...b.payment, start: "now" }); customers.unshift(c); const a = applications.find((x) => x.id === b.application_id); if (a) Object.assign(a, { status: "approved", business_id: c.id }); return { id: c.id }; }],
  [/^POST \/admin\/customers\/(.+)\/payments$/, ([, id], b) => { takePayment(find(customers, id), b); return done; }],
  [/^PUT \/admin\/customers\/(.+)$/, ([, id], b) => Object.assign(find(customers, id), b, "daily_limit" in b ? { fixed_limit: b.daily_limit, daily_limit: b.daily_limit ?? 10 } : {})], [/^PUT \/admin\/applications\/(.+)$/, ([, id], b) => Object.assign(find(applications, id), b)],
  [/^POST \/admin\/pages\/(.+)\/(.+)\/take-down$/, ([, , id], b) => Object.assign(find(reports, id), { taken_down: b.down })], [/^POST \/admin\/abuse\/(.+)\/close$/, ([, id]) => Object.assign(find(reports, id), { status: "closed" })],
];

// --- Saved in this browser, so changes survive a reload and show in other tabs.
const KEY = "dakflow-sample-3"; // a new name when the form of the data changes
const lists = { offers, smtp, invoices, appointments, invitations, payments, customers, applications, reports } as Record<string, Row[]>;
const starting = JSON.stringify({ biz, calendar, stopAll, last, lists });
function restore() {
  if (typeof localStorage === "undefined") return;
  let saved = localStorage.getItem(KEY);
  // The dates are counted from today, so a sample older than a week starts again.
  if (saved && Date.now() - JSON.parse(saved).savedAt > 7 * 864e5) saved = null;
  const v = JSON.parse(saved ?? starting);
  Object.assign(biz, v.biz); Object.assign(calendar, v.calendar); stopAll = v.stopAll; last = v.last;
  for (const [name, rows] of Object.entries(lists)) rows.splice(0, rows.length, ...(v.lists[name] ?? []));
}
function save() {
  if (typeof localStorage !== "undefined") try { localStorage.setItem(KEY, JSON.stringify({ savedAt: Date.now(), biz, calendar, stopAll, last, lists })); } catch { /* full or blocked: changes last until a reload */ }
}

export async function demo(method: string, address: string, body?: unknown): Promise<any> {
  const [path, query = ""] = address.split("?");
  restore();
  if (method === "GET") {
    for (const [route, answer] of GET) { const m = path.match(route); if (m) return structuredClone(answer(m, new URLSearchParams(query))); }
    throw new DemoError(`The sample has no data for ${path}`, 404);
  }
  for (const [route, act] of POST) { const m = `${method} ${path}`.match(route); if (m) { const answer = structuredClone(await act(m, body)); save(); return answer; } }
  return done; // everything else only shows its thank-you message
}
