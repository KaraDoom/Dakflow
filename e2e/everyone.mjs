// What the super admin does for all customers at once: prices, and one email to everybody. Needs phase1.mjs first.
import { readFileSync } from "node:fs";
import { BASE, PASSWORD, check, mail, mails, shot, start, totp } from "./lib.mjs";

const { secret, owner, adminEmail } = JSON.parse(readFileSync("/tmp/clivoy-e2e.json", "utf8")), { browser, open, problems } = await start(), smtp = process.env.SMTP_HOST || "localhost";
const admin = await open(), visitor = await open(), press = (p, name) => p.getByRole("button", { name, exact: true }).click(), part = (name) => admin.getByRole("region", { name, exact: true });
await admin.goto(`${BASE}/admin/login`); await admin.getByLabel("Email").fill(adminEmail); await admin.getByLabel("Password", { exact: true }).fill(PASSWORD); await press(admin, "Continue");
// A code works once, so wait for the next one if another test just used this one.
for (let i = 0; i < 8; i++) { await admin.getByLabel("Code").fill(totp(secret)); await press(admin, "Sign in"); if (await admin.getByRole("heading", { name: "Admin home" }).waitFor({ timeout: 5000 }).then(() => true, () => false)) break; }
await admin.getByRole("heading", { name: "Admin home" }).waitFor();

// Prices
await admin.goto(`${BASE}/admin/prices`); await part("Starter").waitFor(); await shot(admin, "admin-prices");
await part("Starter").getByLabel("Price a month ($)").fill("abc"); await press(admin, "Save prices"); await admin.getByText("Not saved. Check the line marked above.").waitFor(); check(await part("Starter").locator(".help--error").count() === 1, "a wrong price is not saved, and the line is marked");
await part("Starter").getByLabel("Price a month ($)").fill("7.5"); await part("Starter").getByLabel("Emails a month").fill("1500"); await part("Extra emails").getByLabel("Price of a pack ($)").fill("4");
await press(admin, "Save prices"); await admin.getByText("Saved. See the prices on the site").waitFor(); check(await part("Starter").getByLabel("Price a month ($)").inputValue() === "7.50", "the admin saves new prices");
await visitor.goto(BASE); const prices = visitor.locator("#pricing"); check(/\$7\.50/.test(await prices.innerText()) && /1,500 a month/.test(await prices.innerText()) && /extra emails cost \$4,/.test(await prices.innerText()), "the site shows them at once");
await visitor.goto(`${BASE}/apply`); await visitor.locator("option", { hasText: "Starter, 1,500 emails, $7.50 a month" }).waitFor({ state: "attached" }); check(true, "the application form shows them too");
await press(admin, "Use the first prices again"); await press(admin, "Use the first prices"); for (let i = 0; i < 50 && await part("Starter").getByLabel("Price a month ($)").inputValue() !== "5.00"; i++) await admin.waitForTimeout(100); await admin.getByRole("button", { name: "Save prices" }).waitFor();
check(await part("Starter").getByLabel("Price a month ($)").inputValue() === "5.00" && await admin.getByRole("button", { name: "Use the first prices again" }).count() === 0, "the first prices come back");

// Clivoy's own email must work before the admin can write
await admin.goto(`${BASE}/admin/set-up`); const own = admin.locator("form", { hasText: "Clivoy’s own email" });
await own.getByLabel("Send from").fill("hello@example.com"); await own.getByLabel("Your own address").fill(adminEmail); await own.getByLabel("Server (SMTP)").fill(smtp); await own.getByLabel("Security").selectOption("none"); await own.getByLabel("Port").fill("1025");
await press(own, "Save and send a test"); await own.getByText("Saved. A test email was sent to").waitFor();

// One email to all customers
const write = async (who, subject) => { await admin.goto(`${BASE}/admin/email`); await admin.getByLabel("Send to").selectOption(who); await admin.getByLabel("Subject").fill(subject); await admin.getByLabel("Message").fill("Hello\nOur prices change in March."); }, mark = Date.now() % 1e6;
const everyone = async () => { await admin.getByRole("button", { name: /^Send to \d+ customers?$/ }).click(); await admin.getByRole("button", { name: /^Yes, send to/ }).click(); await admin.getByText("Back to write email").waitFor(); };
await write("notice", `Notice ${mark}`); await shot(admin, "admin-write-all"); await press(admin, "Send me a test"); await admin.getByText(`The mail server accepted your email to ${adminEmail}`).waitFor(); check(await mail(adminEmail, `Notice ${mark}`), "the admin gets a test first");
await everyone(); await shot(admin, "admin-all-waiting"); const notice = await mail(owner, `Notice ${mark}`, 0, 90); check(notice.Text.includes("has a Clivoy account") && !notice.Text.includes("opt-out"), "the customer gets the notice");
await admin.locator(".facts div", { hasText: "Waiting" }).getByText("0", { exact: true }).waitFor({ timeout: 90000 }); await shot(admin, "admin-all-sent");
await write("news", `News ${mark}`); await everyone(); const news = await mail(owner, `News ${mark}`, 0, 90), link = news.Text.match(/http\S+\/opt-out\/\S+/)[0];
await visitor.goto(link); await shot(visitor, "stop-news"); await press(visitor, "Stop emails"); await visitor.getByText("gets no more news and offers from Clivoy").waitFor(); check(true, "the customer stops the news");
const before = await mails(owner); await admin.goto(`${BASE}/admin/email`); await admin.getByLabel("Send to").selectOption("news"); await admin.getByText(/There is no active customer|This goes to/).waitFor(); await admin.getByRole("link", { name: `News ${mark}` }).waitFor(); await shot(admin, "admin-write-news"); check(await mails(owner) === before, "the list shows what was sent");

// On a phone
const phone = await open({ viewport: { width: 375, height: 800 }, storageState: await admin.context().storageState() });
await phone.goto(`${BASE}/admin/email`); await phone.getByRole("link", { name: `Notice ${mark}` }).click(); await phone.getByText("Each customer").waitFor(); await shot(phone, "phone-admin-all");
for (const path of ["prices", "email"]) { await phone.goto(`${BASE}/admin/${path}`); await phone.locator("form").waitFor(); await shot(phone, `phone-admin-${path}`); }
check(problems.length === 0, `no errors in the browser ${problems.join("\n")}`);
await browser.close();
