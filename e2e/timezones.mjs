// A business in New York, its guests on phones in London. Run after phase1.mjs, which creates the admin it signs in as.
import { readFileSync } from "node:fs";
import { BASE, PASSWORD, check, mail, pickDay, shot, start, totp } from "./lib.mjs";

const { browser, open, problems } = await start();
const { secret, adminEmail } = JSON.parse(readFileSync("/tmp/clivoy-e2e.json", "utf8"));
const id = Date.now().toString(36), owner = `hudson-${id}@example.com`, ZONE = "America/New_York";
const phone = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, timezoneId: "Europe/London" };
const day = (n) => new Intl.DateTimeFormat("en-CA", { timeZone: ZONE }).format(Date.now() + n * 864e5);
const press = (p, name) => p.getByRole("button", { name, exact: true }).click();

const admin = await open();
await admin.goto(`${BASE}/admin/login`); await admin.getByLabel("Email").fill(adminEmail); await admin.getByLabel("Password").fill(PASSWORD); await press(admin, "Continue");
await admin.getByLabel("Code").waitFor();
for (let n = 0; n < 4 && !/\/admin$/.test(admin.url()); n++) { // a code works once, and another test may have used this one
  await admin.getByLabel("Code").fill(totp(secret)); await press(admin, "Sign in"); await admin.waitForURL(/\/admin$/, { timeout: 11000 }).catch(() => {});
}
await admin.goto(`${BASE}/admin/customers/new`); await admin.getByLabel("Business name").fill("Hudson Books"); await admin.getByLabel("Email", { exact: true }).fill(owner);
await admin.getByLabel("Plan", { exact: true }).selectOption("starter"); await admin.getByLabel("Reference").fill("T1"); await press(admin, "Create and email the link");

// The device knows the zone
const me = await open({ timezoneId: ZONE });
await me.goto((await mail(owner, "Set your Clivoy password")).Text.match(/http\S+set-password\S*#\S+/)[0]);
await me.getByLabel("New password").fill(PASSWORD); await me.getByLabel("Time zone").waitFor(); await shot(me, "first-password");
check(await me.getByLabel("Time zone").inputValue() === ZONE, "the first password page fills in the zone of the device");
await press(me, "Save password"); await me.getByRole("heading", { name: "Password saved" }).waitFor();
await me.goto(`${BASE}/login`); await me.getByLabel("Email").fill(owner); await me.getByLabel("Password").fill(PASSWORD); await press(me, "Sign in"); await me.getByRole("heading", { name: "Home" }).waitFor();
await me.goto(`${BASE}/app/settings`); await me.getByLabel("Time zone").waitFor(); check(await me.getByLabel("Time zone").inputValue() === ZONE, "Settings show the zone");

// An invitation
await me.goto(`${BASE}/app/invitations/new`); await me.getByLabel("Title").fill("Reading night"); await me.getByLabel("Date").fill(day(20)); await me.getByLabel("Start time").fill("18:30"); await me.getByLabel("Place").fill("12 Bleecker St");
await me.locator(".card__when").getByText(/6:30 pm \(New York time, GMT-[45]\)/).waitFor(); await shot(me, "zone-invitation-form");
await me.getByLabel("Date").fill("0002-01-01"); await me.getByLabel("Title").waitFor(); await me.getByLabel("Date").fill(day(20)); // a year that is half typed
await press(me, "Create invitation"); await me.getByRole("heading", { name: "Share the link" }).waitFor();
const link = new URL(await me.getByRole("link", { name: "WhatsApp" }).getAttribute("href")).searchParams.get("text").match(/http\S+/)[0];
const guest = await open(phone); await guest.goto(link); await guest.getByText(/6:30 pm \(New York time, GMT-[45]\)/).waitFor(); await shot(guest, "zone-invitation-phone"); check(true, "a guest in London sees New York time, by name");

// A booking
await me.goto(`${BASE}/app/appointments/settings/hours`); await me.getByText(/In New York time, GMT-[45]/).waitFor(); await shot(me, "zone-booking-settings");
await me.goto(`${BASE}/app/appointments/types/new`); await me.getByLabel("Name", { exact: true }).fill("Book advice"); await me.getByLabel("Length").selectOption("60"); await me.getByLabel("Phone call").uncheck(); await me.getByLabel("In person").check(); await press(me, "Add meeting type"); await me.getByText("1 hour, In person").waitFor();
await me.goto(`${BASE}/app/email-accounts/new`); await me.getByLabel("Name for this account").fill("Main"); await me.getByLabel("From name").fill("Hudson Books"); await me.getByLabel("From email").fill(`shop-${id}@example.com`);
await press(me, "Use the test mail server"); await me.getByLabel("Server", { exact: true }).fill(process.env.SMTP_HOST || "localhost"); await press(me, "Save and test"); await me.getByText("Working", { exact: true }).waitFor();
await me.goto(`${BASE}/app/appointments/settings/online`); await me.getByLabel("Let clients book with my link").check(); await press(me, "Save online booking"); await me.getByRole("heading", { name: "Your booking link" }).waitFor();
const book = await me.locator('a[href*="/book/"]').first().getAttribute("href"), visitor = `visitor-${id}@example.org`;
await guest.goto(book); await guest.getByText(/Times are in New York time, GMT-[45]/).waitFor(); await pickDay(guest, 1); await guest.locator(".slots").last().getByText("11:00 am", { exact: true }).click(); await press(guest, "Continue with 11:00 am");
await guest.getByText(/11:00 am \(New York time, GMT-[45]\)/).waitFor(); await shot(guest, "zone-booking-phone");
await guest.getByLabel("Your name").fill("Oliver"); await guest.getByLabel("Your email").fill(visitor); await press(guest, "Book this time"); await guest.getByRole("heading", { name: "You are booked" }).waitFor();
check(/11:00 am \(New York time, GMT-[45]\)/.test((await mail(visitor, "Your appointment is booked")).Text), "the booking email names the zone");
await guest.getByRole("link", { name: "Open my appointment" }).click(); await guest.getByText(/11:00 am to 12:00 pm \(New York time, GMT-[45]\)/).waitFor(); await shot(guest, "zone-appointment-phone");

// A proposal
await me.goto(`${BASE}/app/proposals/new`); await me.getByText(/end of day \(New York time, GMT-[45]\)/).first().waitFor(); await shot(me, "zone-proposal-form"); check(true, "a proposal names the zone of its last day");

// The business moves to India
await me.goto(`${BASE}/app/settings`); await me.getByLabel("Time zone").selectOption("Asia/Kolkata"); await me.getByText("1 coming appointment will show a different clock time.").waitFor(); await shot(me, "zone-change");
await press(me, "Save settings"); await me.getByText("Saved.").waitFor(); await me.getByText("will show a different clock time").waitFor({ state: "detached" });
await me.goto(`${BASE}/app/appointments`); await me.locator("tbody a").first().getByText(/(8:30|9:30) pm$/).waitFor(); check(true, "after a change the appointment shows at the same real time");
await me.goto(`${BASE}/app/invitations`); await me.getByText(/6:30 pm \(New York time, GMT-[45]\)/).waitFor(); await guest.goto(link); await guest.getByText(/6:30 pm \(New York time/).waitFor(); check(true, "the invitation keeps its zone");
check(problems.length === 0, `no errors in the browser ${problems.join("\n")}`);
await browser.close();
