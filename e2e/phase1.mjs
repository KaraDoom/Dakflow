// From an application to a paid invoice, in a real browser. Needs an admin created with `app.cli create-admin`,
// whose password link has not been used yet: ADMIN_EMAIL=admin@example.com node e2e/phase1.mjs
import { writeFileSync } from "node:fs";
import { BASE, PASSWORD, check, mail, mails, shot, start, totp } from "./lib.mjs";

const { browser, open, problems } = await start();
const id = Date.now().toString(36), owner = `owner-${id}@example.com`, client = `client-${id}@example.org`;
const adminEmail = process.env.ADMIN_EMAIL || "admin@example.com";
const link = (m) => m.Text.match(/http\S+set-password#\S+/)[0];
const setPassword = async (page, url) => { await page.goto(url); await page.getByLabel("New password").fill(PASSWORD); await page.getByRole("button", { name: "Save password" }).click(); await page.getByRole("heading", { name: "Password saved" }).waitFor(); };

// Visitor
const visitor = await open();
await visitor.goto(BASE); await shot(visitor, "home");
await visitor.getByRole("link", { name: "Apply for an account" }).first().click();
await visitor.getByLabel("Business name").fill(`Meera Foods ${id}`); await visitor.getByLabel("Your name").fill("Meera");
await visitor.getByLabel("Email", { exact: true }).fill(owner); await visitor.getByLabel("Phone").fill("9999999999");
await visitor.getByLabel("What does your business do?").fill("Home-made tiffin for offices"); await visitor.getByLabel("No", { exact: true }).check();
await shot(visitor, "apply");
await visitor.getByRole("button", { name: "Send application" }).click();
await visitor.getByRole("heading", { name: "We have your application" }).waitFor();
check(await mail(adminEmail, `Meera Foods ${id}`), "the admin is told about the application");

// Admin
const admin = await open();
await setPassword(admin, link(await mail(adminEmail, "Set your DakFlow password")));
await admin.getByRole("link", { name: "Sign in" }).last().click();
await admin.getByLabel("Email").fill(adminEmail); await admin.getByLabel("Password").fill(PASSWORD); await admin.getByRole("button", { name: "Continue" }).click();
await admin.getByRole("heading", { name: "Turn on two-step verification" }).waitFor(); await shot(admin, "two-step");
const secret = await admin.locator(".fig").innerText();
writeFileSync("/tmp/dakflow-e2e.json", JSON.stringify({ secret, owner, adminEmail }));
await admin.getByLabel("Code").fill(totp(secret)); await admin.getByRole("button", { name: "Sign in" }).click();
await admin.getByRole("heading", { name: "Admin home" }).waitFor(); await admin.getByText("Active customers").waitFor(); await shot(admin, "admin-home");
await admin.getByRole("link", { name: "Applications" }).click(); await admin.getByRole("heading", { name: `Meera Foods ${id}` }).waitFor(); await shot(admin, "admin-applications");
await admin.getByRole("link", { name: "Create customer" }).first().click();
await admin.waitForFunction((v) => document.querySelector("[name=email]")?.value === v, owner);
await admin.getByLabel("Plan", { exact: true }).selectOption("starter");
check(await admin.getByLabel("Amount received").inputValue() === "249.00", "the usual price is filled in");
await admin.getByLabel("Reference").fill("UTR123"); await shot(admin, "admin-new-customer");
await admin.getByRole("button", { name: "Create and email the link" }).click();
await admin.getByRole("heading", { name: `Meera Foods ${id}` }).waitFor(); await admin.getByText("1,000 left").waitFor(); await shot(admin, "admin-customer");

// Customer
const me = await open();
await setPassword(me, link(await mail(owner, "Set your DakFlow password")));
await me.getByRole("link", { name: "Sign in" }).last().click();
await me.getByLabel("Email").fill(owner); await me.getByLabel("Password").fill(PASSWORD); await me.getByRole("button", { name: "Sign in" }).click();
await me.getByRole("heading", { name: "Set up DakFlow" }).waitFor(); await shot(me, "home-empty");
await me.getByRole("link", { name: "Open settings" }).click();
await me.getByLabel("Address").fill("12 MG Road\nPune 411001"); await me.getByLabel("UPI ID").fill("meera@upi");
await me.getByRole("button", { name: "Save settings" }).click(); await me.getByText("Saved.").waitFor(); await shot(me, "settings");
await me.getByRole("link", { name: "Accounts", exact: true }).click(); await me.getByRole("link", { name: "Connect account" }).click();
await me.getByLabel("Name for this account").fill("Main"); await me.getByLabel("From name").fill("Meera Foods"); await me.getByLabel("From email").fill(`billing-${id}@example.com`);
await me.getByLabel("Server", { exact: true }).fill("localhost"); await me.getByLabel("Port").fill("1025"); await shot(me, "smtp-form");
// Mailpit has no encryption. The form does not offer that, so the test sets it through the same API.
await me.evaluate(async (email) => { const r = await fetch("/api/smtp", { method: "POST", headers: { "X-DakFlow": "1", "Content-Type": "application/json" }, body: JSON.stringify({ label: "Main", from_name: "Meera Foods", from_email: email, host: "localhost", port: 1025, security: "none", username: "", password: "", daily_limit: 100 }) }); if (!r.ok) throw new Error(await r.text()); }, `billing-${id}@example.com`);
await me.goto(`${BASE}/app/email-accounts`); await me.getByRole("button", { name: "Test now" }).click(); await me.getByText("Working", { exact: true }).waitFor(); await shot(me, "smtp-list");

await me.goto(`${BASE}/app/invoices/new`);
await me.getByRole("button", { name: "Save and review" }).click(); await me.getByText("Client name is empty.").first().waitFor();
await me.getByLabel("Name", { exact: true }).fill("Ravi Traders"); await me.getByLabel("Email", { exact: true }).fill(client);
await me.getByLabel("Description").fill("Lunch for 30 people"); await me.getByLabel("Quantity").fill("30"); await me.getByLabel("Price").fill("120.50");
await me.getByRole("button", { name: "Add item" }).click(); await me.getByLabel("Description").nth(1).fill("Delivery"); await me.getByLabel("Price").nth(1).fill("199.99");
check((await me.locator(".sheet__total").innerText()).includes("₹3,814.99"), "the total is exact"); await shot(me, "invoice-form");
await me.getByRole("button", { name: "Save and review" }).click(); await me.getByRole("heading", { name: "Invoice INV-0001" }).waitFor();
await me.getByText("You have 1,000 left").waitFor(); await shot(me, "invoice-draft");
await me.getByRole("button", { name: "Send invoice" }).dblclick();
await me.getByText("Accepted by server").waitFor(); await shot(me, "invoice-sent");
const sent = await mail(client, "Invoice INV-0001");
check(sent.Attachments.length === 1 && sent.Attachments[0].ContentType === "application/pdf", "the client gets the PDF");
check(await mails(client) === 1, "a double-click sends one email");

// The client
const phone = await open({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
await phone.goto(sent.Text.match(/http\S+\/i\/\S+/)[0]); await phone.getByRole("link", { name: "Pay with a UPI app" }).waitFor();
check((await phone.getByRole("link", { name: "Pay with a UPI app" }).getAttribute("href")).startsWith("upi://pay?pa=meera@upi"), "the UPI button is right"); await shot(phone, "client-invoice-phone");
await me.getByRole("button", { name: "Mark as paid" }).click(); await me.getByRole("button", { name: "Mark as unpaid" }).waitFor();
await phone.reload(); await phone.getByText("Paid", { exact: true }).waitFor(); check(true, "the client sees it as paid");
await phone.goto(sent.Text.match(/http\S+\/opt-out\/\S+/)[0]); await phone.getByRole("button", { name: "Stop emails" }).click(); await phone.getByRole("heading", { name: "Emails stopped" }).waitFor(); check(true, "the client can opt out");

// CSV
const csv = `Customer,Email,Item,Qty,Rate\n${Array.from({ length: 12 }, (_, n) => `Client ${n},c${n}-${id}@example.org,Tiffin plan,1,${1000 + n}`).join("\n")}\nBroken,not-an-email,Tiffin,1,abc\n`;
await me.goto(`${BASE}/app/invoices/upload`); await me.getByLabel("CSV file").setInputFiles({ name: "clients.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
await me.getByRole("button", { name: "Check rows" }).waitFor(); await shot(me, "csv-map"); await me.getByRole("button", { name: "Check rows" }).click();
await me.getByText("1 row needs fixing").waitFor(); await shot(me, "csv-preview");
await me.getByRole("button", { name: "Create 12 drafts and skip 1" }).click(); await me.getByRole("button", { name: "Send 12 invoices" }).click();
await me.getByRole("heading", { name: "Invoices queued" }).waitFor();
check(await mail(`c11-${id}@example.org`, "INV-0013"), "all CSV invoices are sent");
await me.goto(`${BASE}/app`); await me.getByText("987").waitFor(); await shot(me, "home-full");
await me.goto(`${BASE}/app/invoices`); await me.getByText("INV-0013").waitFor(); await shot(me, "invoice-list");
await me.goto(`${BASE}/app/emails`); await me.getByText("INV-0013").waitFor(); await shot(me, "emails"); await me.goto(`${BASE}/app/usage`); await me.getByText("UTR123").waitFor(); await shot(me, "usage");
await me.setViewportSize({ width: 390, height: 844 });
for (const [path, name] of [["", "home"], ["/invoices", "invoice-list"], ["/invoices/new", "invoice-form"], ["/email-accounts", "smtp-list"]]) { await me.goto(`${BASE}/app${path}`); await me.waitForLoadState("networkidle"); await shot(me, `${name}-phone`); }
await visitor.setViewportSize({ width: 390, height: 844 }); await visitor.goto(BASE); await shot(visitor, "home-phone");

// Admin controls
for (const p of ["sending", "payments", "activity", "customers"]) { await admin.goto(`${BASE}/admin/${p}`); await admin.waitForLoadState("networkidle"); await shot(admin, `admin-${p}`); }
await admin.goto(`${BASE}/admin`); await admin.getByRole("button", { name: "Stop all sending" }).click(); await admin.getByRole("button", { name: "Stop all", exact: true }).click(); await admin.getByText("All sending is stopped").waitFor(); check(true, "the stop-all switch works");
await admin.getByRole("button", { name: "Allow sending again" }).click(); await admin.getByRole("button", { name: "Allow sending", exact: true }).click(); await admin.getByText("Sending is on").waitFor();
check(problems.length === 0, `no errors in the browser ${problems.join("\n")}`);
await browser.close();
