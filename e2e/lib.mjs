// Helpers for the browser tests. They need the full app running locally with Mailpit.
import { createHmac } from "node:crypto";
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
const { chromium } = createRequire(import.meta.url)("playwright");

export const BASE = process.env.BASE_URL || "http://localhost:3000";
export const MAIL = process.env.MAILPIT_URL || "http://localhost:8025";
export const SHOTS = process.env.SHOTS_DIR || "";
export const PASSWORD = "correct horse battery";
if (!/^http:\/\/(localhost|127\.0\.0\.1)[:/]/.test(BASE + "/")) throw new Error("These tests create accounts and send test emails, so they only run on localhost.");
if (SHOTS) mkdirSync(SHOTS, { recursive: true });

// Emails from one account leave 5 to 20 seconds apart, so the last one of a batch takes minutes.
export async function mail(to, has, after = 0, seconds = Number(process.env.MAIL_WAIT) || 300) {
  for (let i = 0; i < seconds * 2; i++) {
    const list = await (await fetch(`${MAIL}/api/v1/search?query=${encodeURIComponent(`to:${to}`)}&limit=20`)).json();
    const hit = list.messages.find((m) => m.Subject.includes(has) && Date.parse(m.Created) > after);
    if (hit) return (await fetch(`${MAIL}/api/v1/message/${hit.ID}`)).json();
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error(`No email to ${to} with “${has}”`);
}
export const mails = async (to) => (await (await fetch(`${MAIL}/api/v1/search?query=${encodeURIComponent(`to:${to}`)}`)).json()).messages.length;

export function totp(secret) {
  const bits = [...secret].map((c) => "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567".indexOf(c).toString(2).padStart(5, "0")).join("");
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
  const step = Buffer.alloc(8);
  step.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000)));
  const h = createHmac("sha1", key).update(step).digest(), o = h[19] & 15;
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, "0");
}

export async function start() {
  const browser = await chromium.launch();
  const problems = [];
  const open = async (options = {}) => {
    const context = await browser.newContext({ viewport: { width: 1280, height: 860 }, timezoneId: "Asia/Kolkata", ...options });
    const page = await context.newPage();
    page.setDefaultTimeout(12000);
    page.on("pageerror", (e) => problems.push(`${page.url()}: ${e.message}`));
    page.on("console", (m) => { if (m.type() === "error" && !/status of (4\d\d)/.test(m.text())) problems.push(`${page.url()}: ${m.text()}`); });
    return page;
  };
  return { browser, open, problems };
}
export async function shot(page, name) {
  if (!SHOTS) return;
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  if (wide > 0) throw new Error(`${name}: the page is ${wide}px too wide`);
  await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
}
export const check = (ok, what) => { if (!ok) throw new Error(`Failed: ${what}`); console.log(`ok  ${what}`); };

/** Choose the nth open day in the month calendar. Near the end of a month it goes to the next one. */
export async function pickDay(page, n) {
  const open = page.locator(".date:not([disabled])");
  await open.first().waitFor();
  if (await open.count() <= n) { await page.getByLabel("Month after").click(); await open.nth(n).waitFor(); }
  await open.nth(n).click();
}
