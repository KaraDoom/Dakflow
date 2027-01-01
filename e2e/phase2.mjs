// Appointments and invitations in a real browser. Run after phase1.mjs, which creates the customer it signs in as.
import { readFileSync } from "node:fs";
import { BASE, PASSWORD, check, mail, mails, pickDay, shot, start } from "./lib.mjs";

const { browser, open, problems } = await start();
const { owner } = JSON.parse(readFileSync("/tmp/clivoy-e2e.json", "utf8"));
const id = Date.now().toString(36), visitorEmail = `visitor-${id}@example.org`;
const day = (n) => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(Date.now() + n * 864e5);

const me = await open();
await me.goto(`${BASE}/login`); await me.getByLabel("Email").fill(owner); await me.getByLabel("Password").fill(PASSWORD); await me.getByRole("button", { name: "Sign in" }).click();
await me.getByRole("heading", { name: "Home" }).waitFor();

// Booking settings
await me.goto(`${BASE}/app/appointments`); await me.getByText("No appointments coming up").waitFor(); await shot(me, "appointments-empty");
await me.getByRole("link", { name: "Set up bookings" }).click();
await me.getByRole("link", { name: "Add meeting type" }).click();
await me.getByLabel("Name", { exact: true }).fill("Menu tasting"); await me.getByLabel("Length").selectOption("60"); await me.getByLabel("Phone call").uncheck(); await me.getByLabel("In person").check();
await me.getByRole("button", { name: "Add meeting type" }).click(); await me.getByText("1 hour, In person").waitFor();
await me.getByRole("link", { name: "Working hours" }).click(); await me.getByLabel("Sunday", { exact: true }).check();
await me.getByRole("button", { name: "Save working hours" }).click(); await me.getByText("Working hours saved.").waitFor();
await me.getByLabel("First day").fill(day(5)); await me.getByLabel("Reason").fill("Holiday"); await me.getByRole("button", { name: "Save these days" }).click();
await me.getByRole("button", { name: "Use normal hours" }).waitFor(); await shot(me, "booking-hours");
await me.getByRole("link", { name: "Booking page" }).click(); await me.getByLabel("Let clients book with my link").check(); await me.getByRole("button", { name: "Save online booking" }).click();
await me.getByRole("heading", { name: "Your booking link" }).waitFor(); await shot(me, "booking-settings");
const link = await me.locator('a[href*="/book/"]').first().getAttribute("href");

// A visitor books on a phone
const phone = await open({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
await phone.goto(link); await pickDay(phone, 2); await shot(phone, "booking-phone");
await phone.locator(".slots").last().getByText("11:00 am", { exact: true }).click(); await phone.getByRole("button", { name: "Continue with 11:00 am" }).click();
await phone.getByRole("button", { name: "Book this time" }).click(); await phone.getByText("Client name is empty.").first().waitFor();
await phone.getByLabel("Your name").fill("Farah <b>Khan</b>"); await phone.getByLabel("Your email").fill(visitorEmail); await phone.getByLabel("Your phone").fill("9876543210"); await shot(phone, "booking-details-phone");
await phone.getByRole("button", { name: "Book this time" }).dblclick(); await phone.getByRole("heading", { name: "You are booked" }).waitFor(); await shot(phone, "booking-done-phone");
const confirmation = await mail(visitorEmail, "Your appointment is booked");
check(!JSON.stringify(confirmation).includes("Farah"), "the visitor's text is not in the email");
check(confirmation.Attachments.length + confirmation.Inline.length >= 1, "the email has a calendar invite");
check(await mails(visitorEmail) === 1, "a double tap books once");

// The client's page, opened from the email
await phone.goto(confirmation.Text.match(/http\S+\/a\/\S+/)[0]); await phone.getByRole("button", { name: "Confirm I am coming" }).click(); await phone.getByText("knows that you are coming").waitFor(); await shot(phone, "appointment-phone");
await phone.getByRole("button", { name: "Ask for a new time" }).click(); await pickDay(phone, 3); await phone.getByText("2:00 pm", { exact: true }).click(); await phone.getByRole("button", { name: "Ask for this time" }).click();
await phone.getByText("You asked to move to").waitFor(); await shot(phone, "appointment-asked-phone");

// The business answers
await me.goto(`${BASE}/app`); await me.getByText("1 client waits for your answer about an appointment").waitFor(); await shot(me, "home-with-request");
await me.getByRole("link", { name: "Answer" }).click(); await me.locator("tbody a").first().click();
await me.getByRole("button", { name: "Accept new time" }).waitFor(); await shot(me, "appointment-request"); await me.getByRole("button", { name: "Accept new time" }).click();
check(await mail(visitorEmail, "Your appointment has changed"), "the client is told about the new time");
await me.getByText("Goes out on").waitFor(); await shot(me, "appointment"); check(true, "the reminder waits for its time");

// The form, with a clash
await me.goto(`${BASE}/app/appointments/new`); await me.getByLabel("Date").fill(day(8)); await me.getByText("Free in your working hours").waitFor(); await me.getByLabel("Start time").fill("10:00");
await me.getByLabel("Name", { exact: true }).fill("Office lunch"); await me.getByLabel("Email", { exact: true }).fill(`office-${id}@example.org`); await shot(me, "appointment-form");
await me.getByRole("button", { name: "Book and email the client" }).click(); await me.getByRole("heading", { name: "Emails" }).waitFor();
await me.goto(`${BASE}/app/appointments/new`); await me.getByLabel("Date").fill(day(8)); await me.getByLabel("Start time").fill("10:30");
await me.getByLabel("Name", { exact: true }).fill("Clash"); await me.getByLabel("Email", { exact: true }).fill(`clash-${id}@example.org`); await me.getByRole("button", { name: "Book and email the client" }).click();
await me.getByText("That time was just taken").waitFor(); check(true, "a clash is refused");

// CSV
const d9 = day(9).split("-").reverse().join("/"), d8 = day(8).split("-").reverse().join("/");
const csv = `Client,Email,Service,Date,Time\nAnil,anil-${id}@example.org,Menu tasting,${d9},10:00\nBina,bina-${id}@example.org,Menu tasting,${d9},10:30\nChitra,chitra-${id}@example.org,Menu tasting,${d8},10:00\nDev,dev-${id}@example.org,Menu tasting,${d9},9 PM\n`;
await me.goto(`${BASE}/app/appointments/upload`); await me.getByLabel("CSV file").setInputFiles({ name: "a.csv", mimeType: "text/csv", buffer: Buffer.from(csv) }); await me.getByRole("button", { name: "Check rows" }).click();
await me.getByText("Clashes with row 2 in this file.").waitFor(); await me.getByText("Clashes with an appointment in your calendar.").waitFor(); await me.getByText("Outside your working hours.").waitFor(); await shot(me, "appointment-csv");
await me.getByRole("button", { name: "Book 2 and skip 2" }).click(); await me.getByRole("heading", { name: "Appointments booked" }).waitFor(); check(true, "the CSV books the good rows");
await me.goto(`${BASE}/app/appointments`); await me.getByText("Anil").waitFor(); await shot(me, "appointments");

// Cancel from the client's page
await phone.reload(); await phone.getByRole("button", { name: "Cancel appointment" }).click(); await phone.getByRole("button", { name: "Yes, cancel" }).click(); await phone.getByText("This appointment is cancelled").waitFor();
await me.goto(`${BASE}/app/appointments?view=cancelled`); await me.getByText("Farah <b>Khan</b>").waitFor(); check(true, "the client can cancel, and their text is shown safely");

// Invitation
await me.goto(`${BASE}/app/invitations`); await me.getByText("No invitations yet").waitFor(); await me.getByRole("link", { name: "Create invitation" }).click();
await me.getByLabel("Title").fill("Our new kitchen opens"); await me.getByLabel("Date").fill(day(20)); await me.getByLabel("Start time").fill("18:30"); await me.getByLabel("Place").fill("12 MG Road\nPune"); await me.getByLabel("Message").fill("Come and taste the new menu with us.");
const picture = Buffer.from((await me.evaluate(() => { const c = document.createElement("canvas"); c.width = 1200; c.height = 700; const x = c.getContext("2d"); x.fillStyle = "#c8694a"; x.fillRect(0, 0, 1200, 700); x.fillStyle = "#f3e7da"; x.beginPath(); x.arc(600, 380, 230, 0, 7); x.fill(); return c.toDataURL("image/jpeg"); })).split(",")[1], "base64");
await me.getByLabel("Picture (optional)").setInputFiles({ name: "p.jpg", mimeType: "image/jpeg", buffer: picture }); await me.locator(".card__img").waitFor(); await shot(me, "invitation-form");
await me.getByRole("button", { name: "Create invitation" }).click(); await me.getByRole("heading", { name: "Share the link" }).waitFor();
const wa = new URL(await me.getByRole("link", { name: "WhatsApp" }).getAttribute("href")); check(wa.hostname === "wa.me", "WhatsApp is a plain share link");
const page = wa.searchParams.get("text").match(/http\S+/)[0];
await me.getByLabel("Guests’ email addresses").fill(`g1-${id}@example.org\ng2-${id}@example.org, g1-${id}@example.org`); await me.getByRole("button", { name: "Send 2 invitations" }).click(); await me.getByText("2 emails are queued.").waitFor();
check((await mail(`g1-${id}@example.org`, "Our new kitchen opens")).Text.includes(page), "guests get the link by email");
const guest = await open({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
const headers = (await guest.goto(page)).headers(); check(headers["x-robots-tag"]?.includes("noindex"), "search engines are told to skip the page");
await guest.getByText("Yes, I will come").click(); await guest.getByRole("button", { name: "Send reply" }).click(); await guest.getByText("Name is empty.").waitFor();
await guest.getByLabel("Your name").fill("Ishaan"); await guest.getByLabel("Phone or email").fill("98765"); await guest.getByRole("button", { name: "Send reply" }).click(); await guest.getByText("Enter a full email address or phone number").waitFor();
await guest.getByLabel("Phone or email").fill("98765 43210"); await guest.getByLabel("How many people").fill("3"); await shot(guest, "rsvp-phone"); await guest.getByRole("button", { name: "Send reply" }).click(); await guest.getByText("Your reply is saved").waitFor();
await me.reload(); await me.getByRole("heading", { name: "Share the link" }).waitFor(); await shot(me, "invitation");
await me.getByRole("link", { name: "Guest list" }).click(); await me.getByText("Ishaan").waitFor(); await shot(me, "guests");
const [file] = await Promise.all([me.waitForEvent("download"), me.getByRole("link", { name: "Export CSV" }).click()]); check(readFileSync(await file.path(), "utf8").includes("Ishaan"), "the guest list exports");
await me.goBack(); await me.getByRole("button", { name: "Close replies" }).click(); await me.getByText("Replies are closed").waitFor(); await guest.reload(); await guest.getByText("Replies are closed.").waitFor(); check(true, "closing replies works");
await guest.getByRole("link", { name: "Report abuse" }).click(); await guest.waitForURL(/report/); check(await guest.getByLabel("Address of the page").inputValue() === page, "report abuse knows the page");
await me.goto(`${BASE}/app/emails`); await me.getByText("Reminder: Menu tasting").first().waitFor(); await shot(me, "emails-all-kinds");
await me.setViewportSize({ width: 390, height: 844 });
for (const p of ["appointments", "appointments/settings", "appointments/settings/hours", "appointments/settings/online", "appointments/types/new", "appointments/calendar", "appointments/new", "invitations", "invitations/new"]) { await me.goto(`${BASE}/app/${p}`); await me.waitForLoadState("networkidle"); await shot(me, `${p.replaceAll("/", "-")}-phone`); }
const wide = await open(); await wide.goto(link); await wide.locator(".date").first().waitFor(); await shot(wide, "booking");
check(problems.length === 0, `no errors in the browser ${problems.join("\n")}`);
await browser.close();
