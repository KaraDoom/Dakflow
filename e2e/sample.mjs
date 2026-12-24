// The sample version for Netlify: every screen opens without login or API. Build it with NEXT_PUBLIC_DEMO=1 and run `next start`.
import { BASE, check, shot, start } from "./lib.mjs";
const { browser, open, problems } = await start();
const page = await open(), calls = [];
page.on("request", (r) => { if (new URL(r.url()).pathname.startsWith("/api") || new URL(r.url()).origin !== new URL(BASE).origin && !r.url().startsWith("data:")) calls.push(r.url()); });
const PAGES = ["", "apply", "contact", "terms", "privacy", "refunds", "login", "forgot", "report", "b/sample", "a/a4", "v/e1", "i/i46", "opt-out/x",
  "app", "app/invoices", "app/invoices/new", "app/invoices/upload", "app/invoices/i46", "app/invoices/i45", "app/invoices/i47/edit", "app/appointments", "app/appointments/new", "app/appointments/upload", "app/appointments/settings", "app/appointments/a3",
  "app/invitations", "app/invitations/new", "app/invitations/e1", "app/invitations/e1/edit", "app/invitations/e1/guests", "app/emails", "app/email-accounts", "app/email-accounts/new", "app/email-accounts/m1", "app/usage", "app/settings",
  "admin", "admin/applications", "admin/customers", "admin/customers/new?application=n1", "admin/customers/c1", "admin/payments", "admin/sending", "admin/abuse", "admin/activity"];
for (const p of PAGES) {
  const r = await page.goto(`${BASE}/${p}`); if (r.status() !== 200) throw new Error(`${p} answered ${r.status()}`);
  await page.locator("h1").first().waitFor(); await page.waitForFunction(() => !document.querySelector(".bone"));
  if (await page.locator(".note--error", { hasText: /sample has no data|wrong/ }).count()) throw new Error(`${p} shows an error`);
  await page.getByText("All data is made up").waitFor(); await shot(page, `sample-${p.replace(/\W/g, "-") || "home"}`);
}
check(true, `${PAGES.length} screens open`);
for (const f of ["invoice.pdf", "invitation.jpg", "example.csv"]) if ((await page.request.get(`${BASE}/demo/${f}`)).status() !== 200) throw new Error(f);
await page.goto(`${BASE}/app/invoices/new`); await page.getByLabel("Name", { exact: true }).fill("Test"); await page.getByLabel("Email", { exact: true }).fill("t@example.org"); await page.getByLabel("Description").fill("Work"); await page.getByLabel("Price").fill("100");
await page.getByRole("button", { name: "Save and review" }).click(); await page.getByRole("button", { name: "Send invoice" }).click(); await page.getByText("Sample only. No email was sent.").waitFor(); check(true, "creating and “sending” an invoice works");
await page.goto(`${BASE}/app/appointments/a3`); await page.getByRole("button", { name: "Accept new time" }).click(); await page.getByText("New time: Portrait session").waitFor();
await page.goto(`${BASE}/b/sample`); await page.getByText("First meeting, 30 minutes").click(); await page.getByText(/^Times on/).waitFor(); await page.locator(".slots").last().locator("label").first().click(); await page.getByLabel("Your name").fill("T"); await page.getByLabel("Your email").fill("t@example.org"); await page.getByRole("button", { name: "Book this time" }).click(); await page.getByRole("heading", { name: "You are booked" }).waitFor();
await page.goto(`${BASE}/app/appointments/upload`); await page.getByLabel("CSV file").setInputFiles({ name: "x.csv", mimeType: "text/csv", buffer: Buffer.from("a") }); await page.getByRole("button", { name: "Check rows" }).click(); await page.getByRole("button", { name: "Book 3 and skip 1" }).click(); await page.getByText("3 appointments are in your calendar").waitFor(); check(true, "booking and CSV upload work");
await page.goto(`${BASE}/admin`); await page.getByRole("button", { name: "Stop all sending" }).click(); await page.getByRole("button", { name: "Stop all", exact: true }).click(); await page.getByText("All sending is stopped").waitFor(); check(true, "the admin switch works");
await page.goto(`${BASE}/app`); await page.getByRole("button", { name: "Sign out" }).click(); await page.getByRole("heading", { name: "Sign in" }).waitFor(); await page.getByRole("button", { name: "Sign in" }).click(); await page.getByRole("heading", { name: "Home" }).waitFor();
await page.setViewportSize({ width: 390, height: 844 }); for (const p of ["", "app", "v/e1", "i/i46"]) { await page.goto(`${BASE}/${p}`); await page.waitForLoadState("networkidle"); await shot(page, `sample-phone-${p.replace(/\W/g, "-") || "home"}`); }
check(calls.length === 0, `no calls to an API or another site ${calls.slice(0, 3)}`); check(problems.length === 0, `no errors in the browser ${problems.join("\n")}`);
await browser.close();
