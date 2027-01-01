// The sample version on Vercel or Netlify: every screen and main button works without login or API.
// Build it with `VERCEL=1 npm run build` and run `npx next start -p 3100`. SAMPLE_URL can also be the published site.
import { readFileSync } from "node:fs";
import { check, shot, start } from "./lib.mjs";
const BASE = (process.env.SAMPLE_URL || "http://localhost:3100").replace(/\/$/, "");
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
  await page.getByText("No real emails are sent").waitFor(); await shot(page, `sample-${p.replace(/\W/g, "-") || "home"}`);
}
check(true, `${PAGES.length} screens open`);
for (const f of ["invitation.jpg", "invoices.csv"]) if ((await page.request.get(`${BASE}/demo/${f}`)).status() !== 200) throw new Error(f);
const go = (p) => page.goto(p.startsWith("http") ? p : `${BASE}/${p}`), press = (name, exact = true) => page.getByRole("button", { name, exact }).click(), see = (text) => page.getByText(text).first().waitFor();
const day = (n) => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(Date.now() + n * 864e5), upload = (label, name, mimeType, buffer) => page.getByLabel(label).setInputFiles({ name, mimeType, buffer: Buffer.from(buffer) });
let weekday = 10; while (new Date(day(weekday)).getUTCDay() !== 2) weekday++; // a Tuesday without appointments

// Invoices
await go("app/invoices/new"); await page.getByLabel("Name", { exact: true }).fill("Test Client"); await page.getByLabel("Email", { exact: true }).fill("t@example.org"); await page.getByLabel("Description").fill("Work"); await page.getByLabel("Price").fill("100");
await press("Save and review"); await page.getByRole("heading", { name: "Invoice INV-0048" }).waitFor(); await page.getByRole("link", { name: "Edit" }).click(); await page.waitForURL(/edit/); await page.waitForFunction(() => document.querySelector("[name=client_name], input")?.value); await page.getByLabel("Price").fill("250"); await press("Save changes"); await see("₹250.00");
await press("Send invoice"); await see("Sample only. No email was sent."); const invoice = page.url().split("/").pop();
await go(`i/${invoice}`); await see("Test Client"); await see("₹250.00"); await page.getByRole("button", { name: "Print or save as PDF" }).waitFor();
await go(`app/invoices/${invoice}`); await press("Mark as paid"); await page.getByRole("button", { name: "Mark as unpaid" }).waitFor(); await go(`i/${invoice}`); await page.getByText("Paid", { exact: true }).waitFor();
check(true, "an invoice: create, edit, send, open as the client, mark as paid");
await go("app/invoices/upload"); await upload("CSV file", "c.csv", "text/csv", "Customer,Email,Item,Qty,Rate\nMine One,one@example.org,Tiffin,2,\"1,000\"\nMine Two,two@example.org,Tiffin,1,50\nBad,nope,Tiffin,1,abc\n");
await press("Check rows"); await see("1 row needs fixing"); await press("Create 2 drafts and skip 1"); await press("Send 2 invoices"); await page.getByRole("heading", { name: "Invoices queued" }).waitFor(); await go("app/invoices"); await see("Mine One"); await see("₹2,000.00"); check(true, "an invoice CSV file is really read");
const exact = (name) => page.getByLabel(name, { exact: true });
await go("app/invoices/new"); await exact("Name").fill("Tax Client"); await exact("Email").fill("x@example.org"); await exact("Description").fill("Work"); await page.getByLabel("Price").fill("100"); await exact("Tax (%)").fill("10"); await see("₹110.00");
await exact("Tax type").selectOption("gst"); await exact("Tax (%)").selectOption("18"); await exact("Place of supply").selectOption("27"); await press("Save and review"); await page.getByRole("heading", { name: /^Invoice GST\// }).waitFor(); await see("CGST"); await see("₹118.00"); check(true, "plain tax, and a GST invoice with its own number");
await go("app/invoices/upload"); await page.getByLabel("CSV file").setInputFiles(new URL("../frontend/public/demo/invoices.csv", import.meta.url).pathname); await press("Check rows"); await see("₹17,700.00"); await press("Create 3 drafts"); await page.getByRole("heading", { name: "3 drafts created" }).waitFor(); check(true, "the sample CSV file works, with tax and GST");

// Appointments
await go("app/appointments/settings"); await page.getByLabel("Service name").fill("Menu tasting"); await page.getByLabel("Length in minutes").fill("60"); await press("Add service"); await page.locator("li, tr", { hasText: "Menu tasting" }).first().waitFor();
await page.getByLabel("First day").fill(day(30)); await page.getByLabel("Reason").fill("Holiday"); await press("Block these days"); await page.getByRole("button", { name: "Open again" }).nth(1).waitFor(); await press("Save hours and booking"); await see("Saved.");
await go("b/sample"); await page.getByText("Menu tasting, 1 hour").click(); await see(/^Times on/); await page.locator(".slots").last().locator("label").first().click(); await page.getByLabel("Your name").fill("Online Visitor"); await page.getByLabel("Your email").fill("v@example.org"); await press("Book this time"); await page.getByRole("heading", { name: "You are booked" }).waitFor(); check(true, "booking settings, and a visitor books a new service");
await go("app/appointments"); await page.locator("tbody tr", { hasText: "Online Visitor" }).locator("a").first().click(); await page.waitForURL(/appointments\/s/); const booked = page.url().split("/").pop();
await go(`a/${booked}`); await press("Confirm I am coming"); await see("knows that you are coming"); await press("Ask for a new time"); await page.locator(".day:not([disabled])").nth(3).click(); await page.locator(".slots").last().locator("label").nth(1).click(); await press("Ask for this time"); await see("You asked to move to");
await go(`app/appointments/${booked}`); await press("Accept new time"); await see("New time: Menu tasting"); await go(`a/${booked}`); await press("Cancel appointment"); await press("Yes, cancel"); await see("This appointment is cancelled"); await go("app/appointments?view=cancelled"); await see("Online Visitor"); check(true, "the client confirms, asks for a new time and cancels, and the business sees it");
await go("app/appointments/new"); await page.getByLabel("Date").fill(day(weekday)); await see("Free in your working hours"); await page.getByLabel("Start time").fill("10:00"); await page.getByLabel("Name", { exact: true }).fill("Form Client"); await page.getByLabel("Email", { exact: true }).fill("f@example.org"); await press("Book and email the client"); await page.getByRole("heading", { name: "Emails" }).waitFor();
await go("app/appointments/upload"); const d = day(weekday).split("-").reverse().join("/"); await upload("CSV file", "a.csv", "text/csv", `Client,Email,Service,Date,Time\nAnil,a@example.org,Menu tasting,${d},15:00\nBina,b@example.org,Menu tasting,${d},15:30\nChitra,c@example.org,Menu tasting,${d},10:00\n`);
await press("Check rows"); await see("Clashes with row 2 in this file."); await see("Clashes with an appointment in your calendar."); await press("Book 1 and skip 2"); await page.getByRole("heading", { name: "Appointments booked" }).waitFor(); check(true, "the appointment form, and an appointment CSV with clashes");

// Invitations
await go("app/invitations/new"); await page.getByLabel("Title").fill("Our new kitchen opens"); await page.getByLabel("Date").fill(day(20)); await page.getByLabel("Start time").fill("18:30"); await page.getByLabel("Place").fill("12 MG Road\nPune"); await page.getByLabel("Message").fill("Come and taste.");
await upload("Picture", "p.jpg", "image/jpeg", readFileSync(new URL("../frontend/public/demo/invitation.jpg", import.meta.url))); await page.locator(".card__img").waitFor(); await press("Create invitation"); await page.getByRole("heading", { name: "Share the link" }).waitFor(); const event = page.url();
const share = new URL(await page.getByRole("link", { name: "WhatsApp" }).getAttribute("href")).searchParams.get("text").match(/http\S+/)[0];
await page.getByLabel("Guests’ email addresses").fill("g1@example.org\ng2@example.org, g1@example.org"); await press("Send 2 invitations"); await see("2 emails are queued.");
await go(share); await page.getByRole("heading", { name: "Our new kitchen opens" }).waitFor(); if (!(await page.locator(".card__img").first().evaluate((e) => (e.querySelector("img") ?? e).src ?? "")).startsWith("data:image")) throw new Error("the guest does not see the uploaded picture");
await page.getByText("Yes, I will come").click(); await page.getByLabel("Your name").fill("Ishaan"); await page.getByLabel("Phone or email").fill("98765 43210"); await page.getByLabel("How many people").fill("3"); await press("Send reply"); await see("Your reply is saved");
await go(`${event}/guests`); await see("Ishaan"); const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Export CSV" }).click()]); if (!readFileSync(await file.path(), "utf8").includes("Ishaan")) throw new Error("the guest file is wrong");
await go(event); await press("Close replies"); await see("Replies are closed"); await go(share); await see("Replies are closed."); check(true, "an invitation: create with a picture, email, reply, guest list, export, close replies");
await go("app/email-accounts"); await see("This address can send 10 emails a day"); await see("v=DMARC1; p=none"); await page.getByRole("button", { name: "Copy value" }).waitFor(); check(true, "the DNS record to add is shown");
await go("admin/customers/c1"); await page.getByLabel("Emails a day").fill("300"); await press("Save limit"); await see("Now 300 a day"); await page.getByLabel("Emails a day").fill(""); await press("Save limit"); await see("Now 10 a day"); check(true, "the admin sets a fixed daily limit, and automatic again");
await go("app/emails"); await see("g1@example.org"); await go("app/email-accounts/m1"); await go("app/settings"); await page.getByLabel("Business name").fill("My Shop"); await press("Save settings"); await see("Saved."); await go(`i/${invoice}`); await see("My Shop"); check(true, "settings are kept and show on the invoice");

await page.goto(`${BASE}/admin`); await page.getByRole("button", { name: "Stop all sending" }).click(); await page.getByRole("button", { name: "Stop all", exact: true }).click(); await page.getByText("All sending is stopped").waitFor(); check(true, "the admin switch works");
await page.goto(`${BASE}/app`); await page.getByRole("button", { name: "Sign out" }).click(); await page.getByRole("heading", { name: "Sign in" }).waitFor(); await page.getByRole("button", { name: "Sign in" }).click(); await page.getByRole("heading", { name: "Home" }).waitFor();
await go("admin/customers/new?application=n1"); await page.waitForFunction(() => document.querySelector("[name=email]")?.value); await page.getByLabel("Reference").fill("UTR9"); await press("Create and email the link"); await page.getByRole("heading", { name: "Sunrise Yoga" }).waitFor(); await see("UTR9");
await press("Record a payment"); await page.getByLabel("Payment for").selectOption("extra"); await page.getByLabel("Reference").fill("UTR10"); await press("Record payment"); await see("Payment recorded."); await press("Suspend account"); await press("Suspend"); await see("The account is suspended."); await go("admin/payments"); await see(/UTR10/);
await go("admin/abuse"); await press("Take down page"); await press("Take down"); await page.getByRole("button", { name: "Put the page back" }).waitFor(); check(true, "the admin creates a customer, records payments, suspends, and takes a page down");
await go("app"); const side = page.locator("#nav"), width = async () => (await side.boundingBox()).width; if (await width() !== 240) throw new Error("the sidebar is not 240px");
await press("Close sidebar"); await page.reload(); await page.getByRole("button", { name: "Open sidebar" }).waitFor(); if (await width() !== 64) throw new Error("the sidebar did not stay closed"); await shot(page, "sample-sidebar-closed");
await side.getByRole("link", { name: "Invoices" }).click(); await page.waitForURL(/invoices/); await press("Open sidebar"); check(await width() === 240, "the sidebar closes to icons, is remembered, and opens again");
await page.setViewportSize({ width: 390, height: 844 }); await go("app"); if (await side.isVisible()) throw new Error("the phone menu starts open"); await press("Open menu"); await shot(page, "sample-phone-menu"); await page.keyboard.press("Escape"); if (await side.isVisible()) throw new Error("Escape does not close the menu");
await press("Open menu"); await side.getByRole("link", { name: "Appointments" }).click(); await page.getByRole("heading", { name: "Appointments" }).waitFor(); check(!(await side.isVisible()), "the phone menu opens, closes with Escape and after a choice"); for (const p of ["", "app", "v/e1", "i/i46"]) { await page.goto(`${BASE}/${p}`); await page.waitForLoadState("networkidle"); await shot(page, `sample-phone-${p.replace(/\W/g, "-") || "home"}`); }
check(calls.length === 0, `no calls to an API or another site ${calls.slice(0, 3)}`); check(problems.length === 0, `no errors in the browser ${problems.join("\n")}`);
await go("app"); await page.getByText("See it as").click(); await press("Start again with new sample data"); await page.waitForURL(/app$/); await go(`i/${invoice}`); await page.getByRole("heading", { name: "This invoice is not available" }).waitFor(); check(true, "“Start again” brings the first sample back");
await browser.close();
