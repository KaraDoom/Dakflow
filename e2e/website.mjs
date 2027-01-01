// The website on Vercel or Netlify, without the app: the public pages work, and nothing pretends to be an account.
// Build it with `VERCEL=1 npm run build`, run `VERCEL=1 npx next start -p 3100`. SITE_URL can also be the published site.
import { check, shot, start } from "./lib.mjs";
const BASE = (process.env.SITE_URL || "http://localhost:3100").replace(/\/$/, ""), { browser, open, problems } = await start(), page = await open(), calls = [];
page.on("request", (r) => { const u = new URL(r.url()); if (u.protocol !== "data:" && (u.pathname.startsWith("/api") || u.origin !== new URL(BASE).origin)) calls.push(r.url()); });
for (const p of ["", "contact", "terms", "privacy", "refunds"]) {
  const r = await page.goto(`${BASE}/${p}`); if (r.status() !== 200) throw new Error(`${p} answered ${r.status()}`);
  await page.locator("h1").first().waitFor(); const made = (await page.locator("body").innerText()).match(/sample|example|northlight|INV-\d+|\.example\b/i); if (made) throw new Error(`${p} shows made-up content: ${made[0]}`); await shot(page, `website-${p || "home"}`);
}
await page.goto(BASE); await page.getByText("$5.00").or(page.getByText("$5", { exact: true })).first().waitFor(); check(true, "the public pages open, with the prices");
for (const p of ["login", "forgot", "set-password", "apply", "report", "opt-out/x", "app", "app/invoices", "app/invoices/i46", "admin", "admin/login", "admin/customers/c1", "a/a4", "b/sample", "i/i46", "p/o2-1", "v/e1"]) {
  await page.goto(`${BASE}/${p}`); await page.getByRole("heading", { name: "Accounts are not open yet" }).waitFor();
  check((await page.locator("body").innerText()).includes("info@clivoy.com"), `/${p} says that accounts are not open`);
}
await shot(page, "website-not-open");
await page.goto(`${BASE}/contact`); await page.getByRole("link", { name: "Sign in" }).click(); await page.getByRole("heading", { name: "Accounts are not open yet" }).waitFor(); check(true, "the Sign in link leads there too");
await page.setViewportSize({ width: 390, height: 844 }); for (const p of ["", "login"]) { await page.goto(`${BASE}/${p}`); await shot(page, `website-${p || "home"}-phone`); }
check(calls.length === 0, `no calls to an API or another site ${calls.slice(0, 3)}`); check(problems.length === 0, `no errors in the browser ${problems.join("\n")}`);
await browser.close();
