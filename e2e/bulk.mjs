// Bulk sending: write one email to many people, add addresses from a file, and the admin's switch. Needs phase1.mjs first.
import { readFileSync } from "node:fs";
import { BASE, PASSWORD, check, mail, shot, start, totp } from "./lib.mjs";

const { secret, owner, adminEmail } = JSON.parse(readFileSync("/tmp/clivoy-e2e.json", "utf8")), { browser, open, problems } = await start(), id = Date.now().toString(36);
const me = await open(), press = (p, name) => p.getByRole("button", { name, exact: true }).click(), to = (n) => `bulk${n}-${id}@example.org`;
await me.goto(`${BASE}/login`); await me.getByLabel("Email").fill(owner); await me.getByLabel("Password").fill(PASSWORD); await press(me, "Sign in"); await me.getByRole("heading", { name: "Home" }).waitFor();
await me.locator("#nav").getByRole("link", { name: "Bulk sending" }).click(); await me.getByText("No bulk emails yet").waitFor(); await shot(me, "bulk-empty");
check(await me.getByRole("link", { name: "Upload appointments" }).isVisible() && await me.getByRole("link", { name: "Upload invoices" }).isVisible(), "one page shows every way to send in bulk");

// Write one, with a typed address and a file
await me.getByRole("link", { name: "Write to many people" }).click(); await me.getByLabel("Subject").fill("We are closed on Monday"); await me.getByLabel("Message", { exact: true }).fill("Hello,\nwe are back on Tuesday.");
await me.getByLabel("Email addresses", { exact: true }).fill(to(1));
const file = (name, text) => me.locator("input[type=file]").setInputFiles({ name, mimeType: "text/csv", buffer: Buffer.from(text) });
await file("book.xlsx", "PK\0\0"); await me.getByText("save it as CSV first").waitFor();
await file("clients.csv", `Name,Email,City\n"Rao, Asha",${to(2)},Pune\nRavi,${to(3).toUpperCase()},Delhi\nNo email,,Goa\n`); await me.getByText("2 addresses added from clients.csv.").waitFor();
await me.getByLabel("Send from").selectOption({ index: 1 }); await shot(me, "bulk-form"); await press(me, "Send to 3 people");
await me.getByRole("heading", { name: "We are closed on Monday", level: 1 }).waitFor(); const page = me.url();
for (const n of [1, 2, 3]) { const m = await mail(to(n), "We are closed on Monday"); check(m.To.length === 1 && !m.Cc?.length && m.Text.includes("back on Tuesday") && m.Text.includes("To stop emails from"), `person ${n} gets an email of their own`); }
await me.reload(); await me.getByText("Accepted by server").first().waitFor(); await shot(me, "bulk-sent");

// The same email to one more person, and not twice
await press(me, "Send it to more people"); await me.getByLabel("Email addresses", { exact: true }).fill(`${to(1)}, ${to(4)}`); await press(me, "Send to 2 people"); await me.getByText("1 email is queued. Left out: 1 already had it.").waitFor(); check(true, "nobody gets it twice");
const last = await mail(to(4), "We are closed on Monday"); const guest = await open(); await guest.goto(last.Text.match(/http\S+\/opt-out\/\S+/)[0]); await guest.getByRole("button").first().click(); await guest.waitForTimeout(800);
await press(me, "Send it to more people"); await me.getByLabel("Email addresses", { exact: true }).fill(to(4)); await press(me, "Send"); await me.getByText("Everyone on this list already has the email, opted out or bounced before.").waitFor(); check(true, "who stopped emails gets no more");

// The admin's switch
const admin = await open(); await admin.goto(`${BASE}/admin/login`); await admin.getByLabel("Email").fill(adminEmail); await admin.getByLabel("Password").fill(PASSWORD); await press(admin, "Continue");
for (let i = 0; i < 8; i++) { await admin.getByLabel("Code").fill(totp(secret)); await press(admin, "Sign in"); if (await admin.getByRole("heading", { name: "Admin home" }).waitFor({ timeout: 5000 }).then(() => true, () => false)) break; }
await admin.goto(`${BASE}/admin/customers`); await admin.locator("tbody a", { hasText: "Meera Foods" }).first().click();
const row = admin.locator("li", { hasText: "Bulk sending" }); await press(row, "Turn off"); await press(row, "Turn off"); await admin.getByText("Bulk sending turned off.").waitFor(); await shot(admin, "admin-bulk-off");
await me.goto(page); await me.getByText("This is turned off for your account").waitFor(); await me.goto(`${BASE}/app/invoices/upload`); await me.getByText("This is turned off for your account").waitFor(); check(await me.locator("#nav").getByRole("link", { name: "Bulk sending" }).count() === 0, "the admin turns bulk sending off");
await press(row, "Turn on"); await admin.getByText("Bulk sending turned on.").waitFor(); await me.goto(page); await me.getByText("Accepted by server").first().waitFor(); check(true, "and on again");

const phone = await open({ viewport: { width: 375, height: 800 }, storageState: await me.context().storageState() });
for (const [path, name] of [["/app/bulk", "list"], ["/app/bulk/new", "form"], [new URL(page).pathname, "sent"]]) { await phone.goto(BASE + path); await phone.locator("h2").first().waitFor(); await phone.waitForFunction(() => !document.querySelector(".bone")); await shot(phone, `phone-bulk-${name}`); }
check(problems.length === 0, `no errors in the browser ${problems.join("\n")}`);
await browser.close();
