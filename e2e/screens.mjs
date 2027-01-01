// Every signed-in screen of the real app, the sidebar, and the admin's controls over a customer. Run it last, because it suspends the customer.
import { readFileSync } from "node:fs";
import { BASE, PASSWORD, check, shot, start, totp } from "./lib.mjs";

const { secret, owner, adminEmail } = JSON.parse(readFileSync("/tmp/clivoy-e2e.json", "utf8")), { browser, open, problems } = await start();
const me = await open(), admin = await open();
const press = (p, name) => p.getByRole("button", { name, exact: true }).click(), ready = async (p) => { await p.locator("h1").first().waitFor(); await p.waitForFunction(() => !document.querySelector(".bone")); };
await me.goto(`${BASE}/login`); await me.getByLabel("Email").fill(owner); await me.getByLabel("Password").fill(PASSWORD); await press(me, "Sign in"); await me.getByRole("heading", { name: "Home" }).waitFor();
await admin.goto(`${BASE}/admin/login`); await admin.getByLabel("Email").fill(adminEmail); await admin.getByLabel("Password").fill(PASSWORD); await press(admin, "Continue"); await admin.getByLabel("Code").fill(totp(secret)); await press(admin, "Sign in"); await admin.getByRole("heading", { name: "Admin home" }).waitFor();

// Each list, each form, and the newest thing in each list
const visit = async (p, path) => {
  const r = await p.goto(`${BASE}${path}`); if (r.status() !== 200) throw new Error(`${path} answered ${r.status()}`);
  await ready(p); if (await p.locator(".note--error").count()) throw new Error(`${path} shows an error`); await shot(p, `screen${path.replace(/\W/g, "-")}`);
};
let seen = 0; const go = async (p, path) => { await visit(p, path); seen++; };
for (const path of ["", "/emails", "/email-accounts", "/email-accounts/new", "/usage", "/settings", "/appointments/settings", "/appointments/settings/hours", "/appointments/settings/online", "/appointments/settings/connections", "/appointments/types/new", "/appointments/calendar"]) await go(me, `/app${path}`);
for (const list of ["proposals", "invoices", "appointments", "invitations", "email-accounts"]) {
  await go(me, `/app/${list}`); const first = await me.locator(`main a[href^="/app/${list}/"]`).evaluateAll((all) => all.map((a) => a.getAttribute("href")).find((h) => /\/[0-9a-f-]{36}$/.test(h)));
  if (!first) throw new Error(`no link in the list of ${list}`); await go(me, first); if (list === "invitations") { await go(me, `${first}/edit`); await go(me, `${first}/guests`); }
  if (list !== "email-accounts") { await go(me, `/app/${list}/new`); if (list !== "invitations") await go(me, `/app/${list}/upload`); }
}
for (const path of ["", "/applications", "/customers", "/customers/new", "/payments", "/sending", "/abuse", "/activity", "/company", "/set-up", "/email"]) await go(admin, `/admin${path}`);
check(true, `${seen} signed-in screens open`);

// The template is real: it can be downloaded, filled in and read back
await me.goto(`${BASE}/app/invoices/upload`); const [file] = await Promise.all([me.waitForEvent("download"), me.getByRole("link", { name: "Download an empty file with the right columns" }).click()]);
await me.getByLabel("CSV file").setInputFiles({ name: "t.csv", mimeType: "text/csv", buffer: Buffer.concat([readFileSync(await file.path()), Buffer.from("A Client,a@example.org,Pune,Work,1,100,01/01/2027,15/01/2027,,,,,,,,,,\n")]) }); await press(me, "Check rows"); await me.getByRole("button", { name: /^Create \d+ drafts?/ }).waitFor(); check(true, "the CSV template works once a row is filled in");

// The sidebar
await me.goto(`${BASE}/app`); const side = me.locator("#nav"), width = async () => (await side.boundingBox()).width; if (await width() !== 240) throw new Error("the sidebar is not 240px");
await press(me, "Close sidebar"); await me.reload(); await me.getByRole("button", { name: "Open sidebar" }).waitFor(); if (await width() !== 64) throw new Error("the sidebar did not stay closed");
await side.getByRole("link", { name: "Invoices" }).click(); await me.waitForURL(/invoices/); await press(me, "Open sidebar"); check(await width() === 240, "the sidebar closes to icons, is remembered, and opens again");
await me.setViewportSize({ width: 390, height: 844 }); await me.goto(`${BASE}/app`); if (await side.isVisible()) throw new Error("the phone menu starts open");
await press(me, "Open menu"); await me.keyboard.press("Escape"); if (await side.isVisible()) throw new Error("Escape does not close the menu");
await press(me, "Open menu"); await side.getByRole("link", { name: "Appointments" }).click(); await me.getByRole("heading", { name: "Appointments" }).waitFor(); check(!(await side.isVisible()), "the phone menu opens, and closes with Escape and after a choice");

// A page is reported, taken down and put back
await me.goto(`${BASE}/app/invitations`); await me.locator("tbody tr").filter({ hasNotText: /Cancelled/ }).locator("a").first().click();
const page = new URL(await me.getByRole("link", { name: "WhatsApp" }).getAttribute("href")).searchParams.get("text").match(/http\S+/)[0], guest = await open();
await guest.goto(page); await guest.getByRole("link", { name: "Report abuse" }).click(); await guest.waitForURL(/report/); await guest.getByLabel("What is wrong?").selectOption({ index: 1 }); await press(guest, "Send report"); await guest.getByRole("heading", { name: "Thank you" }).waitFor();
await admin.goto(`${BASE}/admin/abuse`); await press(admin, "Take down page"); await press(admin, "Take down"); await admin.getByRole("button", { name: "Put the page back" }).waitFor();
await guest.goto(page); await guest.getByRole("heading", { name: "This invitation is not available" }).waitFor(); 
await press(admin, "Put the page back"); await admin.getByRole("button", { name: "Take down page" }).waitFor(); await guest.goto(page); await guest.getByRole("link", { name: "Report abuse" }).waitFor(); check(true, "the admin takes a reported page down and puts it back, and guests see the difference");

// The customer: a fixed limit, extra emails, suspended
await admin.goto(`${BASE}/admin/customers`); await admin.locator("tbody a", { hasText: "Meera Foods" }).first().click(); await admin.getByLabel("Emails a day").first().fill("300"); await press(admin, "Save limit"); await admin.getByText("Now 300 a day").waitFor(); await admin.getByLabel("Emails a day").first().fill(""); await press(admin, "Save limit"); await admin.getByText("Now 300 a day").waitFor({ state: "detached" }); check(true, "the admin sets a fixed daily limit, and automatic again");
await press(admin, "Record a payment"); await admin.getByLabel("Payment for").selectOption("extra"); await admin.getByLabel("Reference").fill("UTR10"); await press(admin, "Record payment"); await admin.getByText("Payment recorded.").waitFor();
await press(admin, "Suspend account"); await press(admin, "Suspend"); await admin.getByText("The account is suspended.").waitFor(); await me.goto(`${BASE}/app`); await me.getByText("Your account is suspended").waitFor(); check(true, "the admin records extra emails and suspends the account, and the customer is told");
check(problems.length === 0, `no errors in the browser ${problems.join("\n")}`);
await browser.close();
