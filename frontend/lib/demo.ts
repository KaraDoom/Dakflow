// Made-up data for the sample version (NEXT_PUBLIC_DEMO=1). It replaces the API completely: nothing is sent,
// and changes stay in this browser tab until the page is reloaded. The real app never loads this file.
import { addDays, dayIn, fromPaise, lineTotal } from "./format";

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

const biz: Row = { name: "Example Studio", email: "hello@example.com", phone: "+91 90000 00000", address: "12 Sample Street\nPune 411001", upi_id: "studio@example", payment_link: "", invoice_prefix: "INV-", next_invoice_number: 48, has_logo: false };
const smtp: Row[] = [
  { id: "m1", label: "Studio email", from_name: "Example Studio", from_email: "hello@example.com", host: "smtp.example.com", port: 465, security: "ssl", username: "hello@example.com", daily_limit: 200, status: "ok", status_detail: "", tested_at: at(-12), spf: "pass", dkim: "pass", dmarc: "missing", checked_at: at(-12), pause_reason: "", imap_host: "imap.example.com", imap_port: 993, imap_username: "hello@example.com", imap_status: "ok", imap_detail: "", paused_until: null, sent_today: 6, waiting: 3 },
];
const send = (kind: string, about: string, about_id: string, to: string, when: string, more: Row = {}): Row => ({ id: newId(), batch_id: "b1", kind, about, about_id, to, status: "accepted", code: 250, response: "2.0.0 OK, queued", attempts: 1, not_before: null, at: when, bounced_at: null, bounce_kind: "", bounce_detail: "", ...more });

const CLIENTS: [string, string][] = [["Asha Rao", "asha@example.org"], ["Bright Bakery", "accounts@bakery.example"], ["Dev Mehta", "dev@example.org"], ["Green Leaf Cafe", "office@greenleaf.example"], ["Imran Shaikh", "imran@example.org"], ["Lotus Events", "hello@lotus.example"], ["Nisha Verma", "nisha@example.org"]];
const WORK = [["Shop photography, one day", "1", "15000.00"], ["Edited pictures", "14", "250.00"], ["Family portrait session", "1", "6500.00"], ["Menu design", "2", "2250.50"]];
const invoice = (n: number, status: string, days: number, paid = false): Row => {
  const [client_name, client_email] = CLIENTS[n % CLIENTS.length], items = [WORK[n % 4], ...(n % 2 ? [WORK[(n + 1) % 4]] : [])].map(([description, quantity, unit_price]) => ({ description, quantity, unit_price, amount: fromPaise(lineTotal(quantity, unit_price)!) }));
  const number = `INV-${String(n).padStart(4, "0")}`, id = `i${n}`;
  const sends = status === "draft" ? [] : [send("invoice", number, id, client_email, at(-days, "11:20"),
    status === "failed" ? { status: "failed", code: 550, response: "5.1.1 This mailbox does not exist" } : status === "unknown" ? { status: "unknown", code: null, response: "Connection lost before the server answered" } : status === "queued" ? { status: "queued", code: null, response: "", attempts: 0 } : {})];
  return { id, number, status, payment_status: paid ? "paid" : "unpaid", client_name, client_email, issue_date: addDays(today, -days), due_date: addDays(today, 14 - days), total: sum(items.map((i) => ({ total: i.amount }))), taken_down: false, client_address: "Pune", notes: "Thank you for your business.", paid_on: paid ? addDays(today, 3 - days) : null, items, sends, blocked: null };
};
const invoices = [invoice(47, "draft", 0), invoice(46, "sent", 1), invoice(45, "unknown", 2), invoice(44, "sent", 3), invoice(43, "failed", 5), invoice(42, "sent", 8, true), invoice(41, "sent", 11, true), invoice(40, "sent", 15), invoice(39, "sent", 19, true), invoice(38, "sent", 24, true)];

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

let stopAll = false;
const usage = () => ({ plan_name: "Growth", plan_ends_at: at(19), period_start: at(-11), period_end: at(19), plan_granted: 3000, plan_left: 2318, extra_left: 500, held: 5, used: 677, left: 2818, percent: 19, warn: false });
const PLANS = { currency: "INR", plans: [{ code: "starter", name: "Starter", monthly_price: "249.00", monthly_emails: 1000 }, { code: "growth", name: "Growth", monthly_price: "599.00", monthly_emails: 3000 }, { code: "business", name: "Business", monthly_price: "1199.00", monthly_emails: 8000 }],
  yearly_months_charged: 10, extra: { price: "149.00", emails: 500 }, smtp_setup_price: "2999.00", limits: { new_account_daily_emails: 50, warn_percent: 80, bounce_pause_percent: 5, bounce_min_accepted: 40, csv_max_rows: 500, booking_notice_minutes: 120, booking_days_ahead: 60, booking_open_per_email: 3, invitation_max_emails: 500 } };
const pay = (id: string, business: string, plan: string, amount: string, days: number): Row => ({ id, business_id: "c1", business, kind: "plan", plan, interval: "monthly", amount, paid_on: addDays(today, -days), method: "UPI", reference: `SAMPLE${id}`, note: "" });
const payments = [pay("p1", "Example Studio", "growth", "599.00", 11), pay("p2", "Bright Bakery", "starter", "249.00", 14), pay("p3", "Lotus Events", "business", "1199.00", 20)];
const customers: Row[] = [["c1", "Example Studio", "Growth", "active", 200], ["c2", "Bright Bakery", "Starter", "active", 50], ["c3", "Lotus Events", "Business", "active", 400], ["c4", "Old Market Traders", null, "suspended", 50]].map(([id, name, plan, status, daily_limit]) => ({ id, name, email: `owner@${String(name).toLowerCase().replace(/\W/g, "")}.example`, status, daily_limit, signed_up: true, plan, plan_ends_at: plan ? at(19) : null, created_at: at(-60) }));
const applications: Row[] = [
  { id: "n1", business_name: "Sunrise Yoga", contact_name: "Ritu", email: "ritu@example.org", phone: "+91 90000 00021", city: "Nashik", website: "", about: "Yoga classes. We want to send class bookings and monthly invoices.", email_provider: "Gmail", plan_code: "starter", gst_registered: false, status: "new", notes: "", business_id: null, created_at: at(-1, "09:40") },
  { id: "n2", business_name: "Kite Tutors", contact_name: "Arjun", email: "arjun@example.org", phone: "+91 90000 00022", city: "Pune", website: "", about: "Home tuition for school students.", email_provider: "Zoho", plan_code: "", gst_registered: true, status: "contacted", notes: "GST registered. Told them that invoices are non-GST only.", business_id: null, created_at: at(-4, "16:15") }];
const reports: Row[] = [{ id: "r1", page_url: "https://dakflow.example/v/sample", reason: "spam", details: "I do not know this business.", reporter_email: "", status: "open", at: at(-1, "20:05"), business_id: "c3", business: "Lotus Events", page_kind: "invitation", taken_down: false, take_down_url: "/admin/pages/invitation/r1/take-down" }];

const find = (rows: Row[], id: string) => rows.find((r) => r.id === id) ?? rows[0];
const past = (r: Row) => r.starts_at <= new Date().toISOString();
const totals = (e: Row) => { const n = (a: string) => e.guests.filter((g: Row) => g.answer === a); return { yes: n("yes").length, maybe: n("maybe").length, no: n("no").length, coming: n("yes").reduce((a: number, g: Row) => a + g.guests, 0) }; };
const pick = (r: Row, ...keys: string[]) => Object.fromEntries(keys.map((k) => [k, r[k]]));
const invoiceRow = (i: Row) => pick(i, "id", "number", "status", "payment_status", "client_name", "client_email", "issue_date", "due_date", "total", "taken_down");
const apptRow = (a: Row) => ({ ...pick(a, "id", "service", "starts_at", "ends_at", "status", "client_name", "client_email", "client_phone", "source", "requested_start", "email_problem", "taken_down"), past: past(a) });
const eventRow = (e: Row) => ({ ...pick(e, "id", "title", "starts_at", "place", "rsvp_open", "taken_down"), past: past(e), totals: totals(e) });
const company = () => pick(biz, "name", "address", "phone", "email");
const list = (rows: Row[]) => ({ rows, more: false });
const allSends = () => [...invoices, ...appointments].flatMap((x) => x.sends as Row[]).concat(invitations.flatMap((e) => e.problems)).sort((a, b) => b.at.localeCompare(a.at));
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
  a.sends.forEach((x: Row) => { x.to = f.client_email; });
  appointments.push(a);
  return a;
}
const move = (a: Row, start: string) => { Object.assign(a, { starts_at: start, ends_at: plus(start, a.minutes), requested_start: null, status: "booked" }); a.sends.unshift(send("change", a.service, a.id, a.client_email, new Date().toISOString())); };

const CSV: Record<string, { fields: [string, string, boolean][]; row: string[]; rows: Row[] }> = {
  "/csv": { fields: [["client_name", "Client name", true], ["client_email", "Client email", true], ["description", "Description", true], ["quantity", "Quantity", false], ["unit_price", "Price", true]], row: ["Asha Rao", "asha@example.org", "Portrait session", "1", "6500"],
    rows: [...CLIENTS.slice(0, 4).map(([client_name, client_email], n) => ({ row: n + 2, errors: [], client_name, client_email, description: "Portrait session", issue_date: today, due_date: null, total: "6500.00", blocked: false })), { row: 6, errors: ["Client email is not a valid email address."] }] },
  "/appointments/csv": { fields: [["client_name", "Client name", true], ["client_email", "Client email", true], ["service", "Service", true], ["date", "Date", true], ["time", "Time", true]], row: ["Asha Rao", "asha@example.org", "First meeting", "15/01/2027", "10:30"],
    rows: [...CLIENTS.slice(0, 3).map(([client_name, client_email], n) => ({ row: n + 2, errors: [], warnings: n === 2 ? ["Outside your working hours."] : [], start: at(12, `${15 + 2 * n}:00`), client_name, client_email, service: "First meeting" })), { row: 5, errors: ["Clashes with row 2 in this file."], warnings: [], start: null, client_name: "Lotus Events", client_email: "hello@lotus.example", service: "First meeting" }] } };

const GET: [RegExp, (m: string[], q: URLSearchParams) => any][] = [
  [/^\/me$/, () => ({ business: biz.name, status: "active", email: "owner@example.com", test_mail: false })],
  [/^\/dashboard$/, () => {
    const coming = appointments.filter((a) => !past(a) && a.status !== "cancelled").sort((a, b) => a.starts_at.localeCompare(b.starts_at)), unpaid = invoices.filter((i) => i.status === "sent" && i.payment_status === "unpaid");
    return { missed_reminders: coming.flatMap((a) => a.sends.filter((x: Row) => x.kind === "reminder" && x.status === "failed").map((x: Row) => ({ id: a.id, client: a.client_name, phone: a.client_phone, starts_at: a.starts_at, why: x.response }))),
      time_requests: coming.filter((a) => a.requested_start).length, coming: coming.slice(0, 5).map((a) => pick(a, "id", "service", "client_name", "starts_at", "status")), timezone: calendar.timezone, unclear: allSends().filter((x) => x.status === "unknown").length,
      usage: usage(), unpaid: unpaid.length, unpaid_total: sum(unpaid), counts: invoices.reduce<Row>((a, i) => ({ ...a, [i.status]: (a[i.status] ?? 0) + 1 }), {}), smtp_ready: true, smtp_count: 1, smtp_problem: null, paused_batches: 0, details_ready: true, daily_limit: 200, sent_today: 6, recent: invoices.slice(0, 6).map(invoiceRow) };
  }],
  [/^\/usage$/, () => ({ usage: usage(), more: false, history: [...allSends().slice(0, 12).map((x, n) => ({ id: n + 2, at: x.at, kind: x.status === "queued" ? "hold" : x.status === "failed" ? "release" : "deduct", available: x.status === "queued" ? -1 : x.status === "failed" ? 1 : 0, held: 0, used: 0, note: "", about: x.about })), { id: 1, at: at(-11), kind: "grant", available: 3000, held: 0, used: 0, note: "Growth plan, month 1", about: null }], payments: [payments[0]] })],
  [/^\/settings$/, () => ({ ...biz })], [/^\/smtp$/, () => smtp],
  [/^\/emails$/, (_, q) => { const s = q.get("status"); return { ...list(allSends().filter((x) => !s || (s === "bounced" ? x.bounced_at : x.status === s))), batches: [] }; }],
  [/^\/invoices$/, (_, q) => { const s = q.get("status"); return list(invoices.filter((i) => matches(i, q.get("q") ?? "", "number", "client_name", "client_email") && (!s || i.status === s || (i.payment_status === s && i.status !== "draft"))).map(invoiceRow)); }],
  [/^\/invoices\/([^/]+)$/, ([, id]) => { const i = find(invoices, id); return { ...i, url: ["draft", "failed"].includes(i.status) ? null : link(`/i/${i.id}`), can_edit: ["draft", "failed"].includes(i.status), can_delete: !i.sends.length }; }],
  [/^\/calendar$/, () => ({ ...calendar, url: link("/b/sample") })],
  [/^\/appointments$/, (_, q) => { const v = q.get("view"); return { ...list(appointments.filter((a) => matches(a, q.get("q") ?? "", "client_name", "client_email", "client_phone") && (v === "past" ? past(a) : v === "cancelled" ? a.status === "cancelled" : !past(a) && a.status !== "cancelled" && (v !== "requests" || a.requested_start))).sort((a, b) => a.starts_at.localeCompare(b.starts_at)).map(apptRow)), timezone: calendar.timezone, has_services: true }; }],
  [/^\/appointments\/times$/, (_, q) => ({ times: free(find(calendar.services, q.get("service_id")!).minutes, q.get("day")!, 1)[q.get("day")!] ?? [] })],
  [/^\/appointments\/([^/]+)$/, ([, id]) => { const a = find(appointments, id); return { ...a, past: past(a), url: link(`/a/${a.id}`), timezone: calendar.timezone }; }],
  [/^\/invitations$/, () => list(invitations.map(eventRow))],
  [/^\/invitations\/([^/]+)$/, ([, id]) => { const e = find(invitations, id); return { ...eventRow(e), ...pick(e, "message", "has_image", "emails", "problems"), url: link(`/v/${e.id}`) }; }],
  [/^\/invitations\/([^/]+)\/guests$/, ([, id], q) => { const e = find(invitations, id); return { title: e.title, totals: totals(e), ...list(e.guests.filter((g: Row) => !q.get("answer") || g.answer === q.get("answer"))) }; }],
  [/^\/public\/site$/, () => ({ legal_name: "", legal_address: "", support_email: "support@example.com", support_phone: "", plans: PLANS })],
  [/^\/public\/invoices\/(.+)$/, ([, id]) => { const i = find(invoices.filter((x) => x.status === "sent"), id); return { ...pick(i, "number", "issue_date", "due_date", "notes", "total", "items"), client: { name: i.client_name, email: i.client_email, address: i.client_address }, business: { ...company(), upi_id: "", payment_link: "https://example.com/pay", logo: "" }, paid: i.payment_status === "paid", upi_url: "", upi_qr: "" }; }],
  [/^\/public\/appointments\/([^/]+)$/, ([, id]) => { const a = find(appointments, id); return { business: company(), timezone: calendar.timezone, ...pick(a, "service", "starts_at", "ends_at", "status", "requested_start"), past: past(a) }; }],
  [/^\/public\/appointments\/([^/]+)\/times$/, ([, id], q) => ({ days: free(find(appointments, id).minutes, q.get("first") ?? today, 7) })],
  [/^\/public\/booking\/([^/]+)$/, () => ({ business: company(), timezone: calendar.timezone, open: calendar.enabled, captcha_key: "", days_ahead: 60, services: calendar.services.filter((s: Row) => s.active).map((s: Row) => pick(s, "id", "name", "minutes")) })],
  [/^\/public\/booking\/([^/]+)\/times$/, (_, q) => ({ days: free(find(calendar.services, q.get("service_id")!).minutes, q.get("first") ?? today, 7) })],
  [/^\/public\/invitations\/([^/]+)$/, ([, id]) => { const e = find(invitations, id); return { ...pick(e, "title", "starts_at", "place", "message", "has_image"), host: biz.name, past: past(e), open: e.rsvp_open && !past(e) }; }],
  [/^\/public\/opt-out\//, () => ({ email: "client@example.org", business: biz.name })],
  [/^\/admin\/auth\/me$/, () => ({ email: "admin@example.com", two_step_done: true, needs_setup: false })],
  [/^\/admin\/dashboard$/, () => ({ stop_all: stopAll, new_applications: applications.filter((a) => a.status === "new").length, customers: customers.filter((c) => c.status === "active").length, open_reports: reports.filter((r) => r.status === "open").length, accepted_today: 143, waiting: 12, unknown: 1, paused_batches: 1, failed_accounts: 1 })],
  [/^\/admin\/customers$/, (_, q) => list(customers.filter((c) => matches(c, q.get("q") ?? "", "name", "email") && (!q.get("status") || c.status === q.get("status"))))],
  [/^\/admin\/customers\/([^/]+)$/, ([, id]) => { const c = find(customers, id); return { ...pick(c, "id", "name", "email", "status", "daily_limit", "signed_up", "created_at"), contact_name: "Sample Owner", phone: biz.phone, address: biz.address, login_email: c.email, usage: c.plan ? { ...usage(), plan_name: c.plan } : { ...usage(), plan_name: null }, sent_today: 6, needed_per_day: 100, upcoming: [], accounts: smtp.map((a) => pick(a, "id", "label", "from_email", "host", "status", "spf", "dkim", "dmarc", "daily_limit")), payments: payments.filter((p) => p.business === c.name) }; }],
  [/^\/admin\/applications\/([^/]+)$/, ([, id]) => find(applications, id)],
  [/^\/admin\/applications$/, (_, q) => list(applications.filter((a) => !q.get("status") || a.status === q.get("status")))], [/^\/admin\/payments$/, () => list(payments)],
  [/^\/admin\/sending-health$/, () => ({ businesses: customers.slice(0, 3).map((c, n) => ({ ...pick(c, "id", "name", "daily_limit", "status"), today: [6, 31, 106][n], waiting: [5, 7, 0][n], accepted: [677, 212, 2904][n], failed: [2, 1, 9][n], unknown: [1, 0, 0][n], bounced: [1, 0, 171][n] })), paused: [], accounts: [] })],
  [/^\/admin\/abuse$/, (_, q) => list(reports.filter((r) => r.status === (q.get("status") || "open")))],
  [/^\/admin\/activity$/, () => list([["admin", "Admin signed in", "", null], ["visitor", "Abuse reported", "spam", "Lotus Events"], ["visitor", "Application received", "Sunrise Yoga", null], ["customer", "Emails queued", "1 invoices", "Example Studio"], ["admin", "Payment recorded", "Growth", "Example Studio"]].map(([actor, action, detail, business], n) => ({ id: 9 - n, at: at(-n, "12:30"), actor, action, detail, business, business_id: business ? "c1" : null })))],
];

const done = { ok: true };
const POST: [RegExp, (m: string[], b: any) => any][] = [
  [/^POST \/admin\/auth\/login$/, () => ({ needs_setup: false })],
  [/^POST \/invoices$/, (_, b) => { const f = b.invoice; if (!f.client_name || !f.client_email) throw new DemoError("Enter the client’s name and email."); const i = invoice(biz.next_invoice_number++, "draft", 0), items = f.items.map((x: Row) => ({ ...x, amount: fromPaise(lineTotal(x.quantity, x.unit_price) ?? 0n) })); Object.assign(i, f, { items, total: sum(items.map((x: Row) => ({ total: x.amount }))) }); invoices.unshift(i); return { id: i.id }; }],
  [/^PUT \/invoices\/(.+)$/, ([, id], b) => { const items = b.items.map((x: Row) => ({ ...x, amount: fromPaise(lineTotal(x.quantity, x.unit_price) ?? 0n) })); Object.assign(find(invoices, id), b, { items, total: sum(items.map((x: Row) => ({ total: x.amount }))) }); return done; }],
  [/^DELETE \/invoices\/(.+)$/, ([, id]) => { invoices.splice(invoices.indexOf(find(invoices, id)), 1); return done; }],
  [/^POST \/invoices\/send$/, (_, b) => { for (const id of b.invoice_ids) { const i = find(invoices, id); i.status = "sent"; i.sends.unshift(send("invoice", i.number, i.id, i.client_email, new Date().toISOString(), { response: "Sample only. No email was sent." })); } return { queued: b.invoice_ids.length }; }],
  [/^POST \/invoices\/(.+)\/paid$/, ([, id], b) => { Object.assign(find(invoices, id), { payment_status: b.paid ? "paid" : "unpaid", paid_on: b.paid ? today : null }); return done; }],
  [/^POST (\/csv|\/appointments\/csv)\/read$/, ([, k]) => { const c = CSV[k]; return { name: "sample.csv (the sample version uses its own file)", content: "sample", headers: c.fields.map((f) => f[1]), rows: c.rows.length, sample: [Object.fromEntries(c.fields.map((f, n) => [f[1], c.row[n]]))], mapping: Object.fromEntries(c.fields.map((f) => [f[0], f[1]])), fields: c.fields.map(([name, label, required]) => ({ name, label, required })) }; }],
  [/^POST (\/csv|\/appointments\/csv)\/preview$/, ([, k]) => ({ rows: CSV[k].rows, total: "26000.00", timezone: calendar.timezone })],
  [/^POST \/csv\/create$/, () => ({ ids: CLIENTS.slice(0, 4).map(() => { const i = invoice(biz.next_invoice_number++, "draft", 0); invoices.unshift(i); return i.id; }) })],
  [/^POST \/appointments\/csv\/create$/, () => { const good = CSV["/appointments/csv"].rows.filter((r) => !r.errors.length); good.forEach((r) => book({ ...r, service_id: "v2" }, "csv")); return { booked: good.length }; }],
  [/^POST \/emails\/(.+)\/(resolve|cancel)$/, ([, id, what], b) => { const x = allSends().find((s) => s.id === id)!; Object.assign(x, what === "cancel" ? { status: "cancelled", response: "Cancelled by you", not_before: null } : { status: b.was_sent ? "accepted" : "failed", response: b.was_sent ? "Marked as sent by you" : "Marked as not sent by you" }); const i = invoices.find((v) => v.sends.includes(x)); if (i) i.status = x.status === "accepted" ? "sent" : "failed"; return done; }],
  [/^PUT \/settings$/, (_, b) => Object.assign(biz, b)], [/^PUT \/calendar$/, (_, b) => Object.assign(calendar, b)],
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
  [/^(POST|DELETE) \/invitations\/(.+)\/image$/, ([, m, id]) => Object.assign(find(invitations, id), { has_image: m === "POST" })],
  [/^POST \/invitations\/(.+)\/rsvp$/, ([, id], b) => Object.assign(find(invitations, id), { rsvp_open: b.open })],
  [/^POST \/invitations\/(.+)\/send$/, ([, id], b) => { const n = b.emails.split(/[\s,;]+/).filter(Boolean).length, e = find(invitations, id).emails; e.accepted = (e.accepted ?? 0) + n; return { queued: n, already: 0, blocked: 0 }; }],
  [/^DELETE \/invitations\/(.+)\/guests\/(.+)$/, ([, id, g]) => { const e = find(invitations, id); e.guests = e.guests.filter((x: Row) => x.id !== g); return done; }],
  [/^POST \/public\/invitations\/(.+)\/rsvp$/, (_, b) => { if (!b.name || !b.contact) throw new DemoError("Enter your name and your phone or email."); return done; }],
  [/^POST \/smtp$/, (_, b) => { const { password, imap_password, ...rest } = b, id = newId(); smtp.push({ ...smtp[0], ...rest, id, sent_today: 0, waiting: 0 }); return { id }; }],
  [/^PUT \/smtp\/(.+)$/, ([, id], b) => { const { password, imap_password, ...rest } = b; return Object.assign(find(smtp, id), rest); }], [/^POST \/smtp\/(.+)\/test$/, ([, id]) => find(smtp, id)],
  [/^DELETE \/smtp\/(.+)$/, ([, id]) => { smtp.splice(smtp.indexOf(find(smtp, id)), 1); return done; }],
  [/^POST \/admin\/stop-all$/, (_, b) => { stopAll = b.on; return done; }],
  [/^POST \/admin\/customers$/, (_, b) => { const c = { ...customers[1], id: newId(), name: b.name ?? b.business_name, email: b.email, signed_up: false }; customers.unshift(c); return { id: c.id }; }],
  [/^PUT \/admin\/customers\/(.+)$/, ([, id], b) => Object.assign(find(customers, id), b)], [/^PUT \/admin\/applications\/(.+)$/, ([, id], b) => Object.assign(find(applications, id), b)],
  [/^POST \/admin\/pages\/(.+)\/(.+)\/take-down$/, ([, , id], b) => Object.assign(find(reports, id), { taken_down: b.down })], [/^POST \/admin\/abuse\/(.+)\/close$/, ([, id]) => Object.assign(find(reports, id), { status: "closed" })],
];

export async function demo(method: string, address: string, body?: unknown): Promise<any> {
  const [path, query = ""] = address.split("?");
  if (method === "GET") {
    for (const [route, answer] of GET) { const m = path.match(route); if (m) return structuredClone(answer(m, new URLSearchParams(query))); }
    throw new DemoError(`The sample has no data for ${path}`, 404);
  }
  for (const [route, act] of POST) { const m = `${method} ${path}`.match(route); if (m) return structuredClone(act(m, body)); }
  return done; // everything else only shows its thank-you message
}
