// The super admin's powers: set-up, writing an email, feature switches, and working in a customer's account. Needs phase1.mjs first.
import { readFileSync } from "node:fs";
import { BASE, PASSWORD, check, mail, shot, start, totp } from "./lib.mjs";

const { secret, owner, adminEmail } = JSON.parse(readFileSync("/tmp/clivoy-e2e.json", "utf8")), { browser, open, problems } = await start(), smtp = process.env.SMTP_HOST || "localhost";
const admin = await open(), me = await open(), press = (p, name) => p.getByRole("button", { name, exact: true }).click();
await admin.goto(`${BASE}/admin/login`); await admin.getByLabel("Email").fill(adminEmail); await admin.getByLabel("Password").fill(PASSWORD); await press(admin, "Continue");
// A code works once, so wait for the next one if another test just used this one.
for (let i = 0; i < 8; i++) { await admin.getByLabel("Code").fill(totp(secret)); await press(admin, "Sign in"); if (await admin.getByRole("heading", { name: "Admin home" }).waitFor({ timeout: 5000 }).then(() => true, () => false)) break; }
await admin.getByRole("heading", { name: "Admin home" }).waitFor();

// Set-up: a server that does not answer is not saved
await admin.getByRole("link", { name: "Set-up" }).click(); const part = admin.locator("form", { hasText: "Clivoy’s own email" }), sent = Date.now();
await part.getByLabel("Send from").fill("hello@example.com"); await part.getByLabel("Your own address").fill(adminEmail); await part.getByLabel("Server (SMTP)").fill(smtp); await part.getByLabel("Security").selectOption("none");
await part.getByLabel("Port").fill("1"); await press(part, "Save and send a test"); await part.getByText("Not saved, because the test email could not be sent").waitFor();
await part.getByLabel("Port").fill("1025"); await press(part, "Save and send a test"); await part.getByText("Saved. A test email was sent to").waitFor(); await shot(admin, "admin-set-up");
check(await mail(adminEmail, "Clivoy can send email", sent - 2000), "the admin sets up Clivoy's own email, and it is tested first");

// Write an email from the customer's page
await admin.goto(`${BASE}/admin/customers`); await admin.locator("tbody a", { hasText: "Meera Foods" }).first().click(); await admin.getByRole("heading", { name: "Features" }).waitFor(); await shot(admin, "admin-customer-full");
const page = admin.url(), facts = await admin.locator("section.section .facts").first().innerText();
check(facts.includes(smtp) && facts.includes("1025"), "the admin sees the customer's mail server and port");
await admin.getByRole("link", { name: "Write email" }).last().click(); await admin.getByText("hello@example.com").waitFor(); check(await admin.getByLabel("To", { exact: true }).inputValue() === owner, "the customer's address is filled in");
await admin.getByLabel("Subject").fill("Welcome aboard"); await admin.getByLabel("Message").fill("Hello\nYour account is ready."); await press(admin, "Send email"); await admin.getByText("The mail server accepted your email").waitFor(); await shot(admin, "admin-write-email");
check((await mail(owner, "Welcome aboard")).Text.includes("Your account is ready."), "the customer gets the admin's email");

// Features
await me.goto(`${BASE}/login`); await me.getByLabel("Email").fill(owner); await me.getByLabel("Password").fill(PASSWORD); await press(me, "Sign in"); await me.getByRole("heading", { name: "Home" }).waitFor();
await me.locator("#nav").getByRole("link", { name: "Invitations" }).waitFor();
await admin.goto(page); const row = admin.locator("li", { hasText: "Invitations" }).filter({ has: admin.getByRole("button") }); await press(row, "Turn off"); await press(row, "Turn off"); await admin.getByText("Invitations turned off.").waitFor();
await me.goto(`${BASE}/app/invitations`); await me.getByText("This is turned off for your account").waitFor(); check(await me.locator("#nav").getByRole("link", { name: "Invitations" }).count() === 0, "a feature that is off leaves the customer's menu"); await shot(me, "feature-off");
await press(row, "Turn on"); await admin.getByText("Invitations turned on.").waitFor(); await me.reload(); await me.getByRole("heading", { name: "Invitations" }).waitFor(); check(true, "and comes back when it is on again");

// Work in the customer's account
await press(admin, "Open their account"); await admin.waitForURL(/\/app$/); await admin.getByText("You opened the account of").waitFor(); await shot(admin, "admin-in-account");
await admin.goto(`${BASE}/app/email-accounts`); await press(admin, "Test now"); await admin.getByText("Working", { exact: true }).first().waitFor();
await press(admin, "Back to admin"); await admin.waitForURL(page); await admin.getByRole("heading", { name: "Features" }).waitFor();
await admin.goto(`${BASE}/app`); await admin.waitForURL(/\/login/); check(true, "the admin opens the customer's account, tests the email account and leaves");
await admin.goto(`${BASE}/admin/activity`); await admin.getByText("Customer account opened").first().waitFor(); check(true, "the activity log shows it");

// On a phone
const phone = await open({ viewport: { width: 375, height: 800 }, storageState: await admin.context().storageState() });
for (const [path, name] of [[page, "customer"], [`${BASE}/admin/set-up`, "set-up"], [`${BASE}/admin/email`, "email"]]) { await phone.goto(path); await phone.locator("h2, form").first().waitFor(); await phone.waitForFunction(() => !document.querySelector(".bone")); await shot(phone, `phone-admin-${name}`); }
check(problems.length === 0, `no errors in the browser ${problems.join("\n")}`);
await browser.close();
