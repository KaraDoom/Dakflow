// Meeting types, the booking page, a booking button on another website, and bigger events. Run after phase2.mjs, in the same business.
import { createServer } from "node:http";
import { readFileSync } from "node:fs";
import { BASE, PASSWORD, check, mail, mails, pickDay, shot, start } from "./lib.mjs";

const { browser, open, problems } = await start();
const { owner } = JSON.parse(readFileSync("/tmp/clivoy-e2e.json", "utf8")), id = Date.now().toString(36);
const day = (n) => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(Date.now() + n * 864e5);
const press = (page, name) => page.getByRole("button", { name, exact: true }).click(), more = (page, name) => page.locator("summary", { hasText: name }).click();
const fill = async (page, fields) => { for (const [k, v] of Object.entries(fields)) await page.getByLabel(k, { exact: k.endsWith("(optional)") }).fill(v); };

const me = await open();
await me.goto(`${BASE}/login`); await fill(me, { Email: owner, Password: PASSWORD }); await press(me, "Sign in"); await me.getByRole("heading", { name: "Home" }).waitFor();

// The look of the page
await me.goto(`${BASE}/app/appointments/settings/online`);
const face = Buffer.from((await me.evaluate(() => { const c = document.createElement("canvas"); c.width = c.height = 500; const x = c.getContext("2d"); x.fillStyle = "#d9b48f"; x.fillRect(0, 0, 500, 500); x.fillStyle = "#1f6f54"; x.beginPath(); x.arc(250, 560, 230, 0, 7); x.fill(); x.fillStyle = "#8a5a3b"; x.beginPath(); x.arc(250, 220, 110, 0, 7); x.fill(); return c.toDataURL("image/jpeg"); })).split(",")[1], "base64");
await me.getByLabel("Your photo").setInputFiles({ name: "me.jpg", mimeType: "image/jpeg", buffer: face }); await me.getByRole("button", { name: "Remove photo" }).waitFor();
await fill(me, { "Name in the link": `meera-${id}`, "Title (optional)": "Talk to Meera", "Text under the title": "Plan your office lunches with me. Choose what suits you." }); await me.getByLabel("Green", { exact: true }).check(); await press(me, "Save the page");
await me.getByText(`/book/meera-${id}`, { exact: false }).first().waitFor(); const link = `${BASE}/book/meera-${id}`;
await me.locator(`a[href="${link}"]`).first().waitFor(); await shot(me, "meet-page-settings");

// Two more meeting types
await me.goto(`${BASE}/app/appointments/types/new`); await me.getByLabel("Name", { exact: true }).fill("First call"); await me.getByLabel("Video call").check(); await me.getByLabel("Link to your video room").fill("https://meet.example.com/meera-room");
await fill(me, { Description: "We talk about your team, your budget and what you like to eat.", Price: "500" }); await me.locator(".chips").getByText("1 hour before").click();
await more(me, "Questions for the client"); await press(me, "Add a question"); await me.getByLabel("Question 1").fill("How many people eat with you?"); await me.getByLabel("Kind of answer").selectOption("choice"); await me.getByLabel("Answers to choose from").fill("Up to 10\n10 to 50\nMore than 50"); await me.getByLabel("Must be answered").check();
await press(me, "Add a question"); await me.getByLabel("Question 2").fill("Anything we should know?"); await me.getByLabel("Kind of answer").nth(1).selectOption("long");
await more(me, "Approval and changes"); await me.getByLabel("Clients can move to another free time by themselves").check(); await shot(me, "meet-type-form");
await press(me, "Add meeting type"); await me.getByText("30 minutes, Phone call or Video call, ₹500.00").waitFor();
await me.goto(`${BASE}/app/appointments/types/new`); await me.getByLabel("Name", { exact: true }).fill("Kitchen visit"); await me.getByLabel("Phone call").uncheck(); await me.getByLabel("At the client’s address").check(); await more(me, "Approval and changes"); await me.getByLabel("I accept each booking myself").check(); await press(me, "Add meeting type");
await me.getByText("30 minutes, At the client’s address").waitFor(); await shot(me, "meet-types");

// A visitor in New York books a video call
const far = await open({ timezoneId: "America/New_York" }), visitor = `far-${id}@example.org`;
await far.goto(link); await far.getByRole("heading", { name: "Talk to Meera" }).waitFor(); await shot(far, "meet-page");
await far.getByRole("link", { name: "First call" }).click(); await far.getByText("Video call", { exact: true }).last().click(); await far.getByLabel("Time zone").waitFor(); check(await far.getByLabel("Time zone").inputValue() === "America/New_York", "a call shows the visitor's own clock");
await pickDay(far, 2); await far.locator(".month__times .slot").nth(3).click(); await shot(far, "meet-calendar"); await far.getByRole("button", { name: /^Continue with/ }).click();
await fill(far, { "Your name": "Noah", "Your email": visitor, "Anything we should know?": "VISITORTEXT http://spam.example" }); await press(far, "Book this time"); await far.getByText("This needs an answer.").first().waitFor();
await far.getByLabel("10 to 50").check(); await shot(far, "meet-details"); await press(far, "Book this time"); await far.getByRole("heading", { name: "You are booked" }).waitFor();
const booked = await mail(visitor, "Your appointment is booked"), all = JSON.stringify(booked);
check(booked.Text.includes("https://meet.example.com/meera-room") && booked.Text.includes("New York time"), "the email has the video link and both clocks"); check(!/VISITORTEXT|Noah|10 to 50/.test(all), "no answer of the visitor is in the email");
const notice = await mail(owner, "New booking: First call"); check(!/VISITORTEXT|Noah/.test(JSON.stringify(notice)), "the business hears about the booking, without the visitor's text");
await far.getByRole("link", { name: "Open my appointment" }).click(); await far.getByRole("link", { name: "Join the video call" }).waitFor(); await shot(far, "meet-appointment");
await press(far, "Move to a new time"); await pickDay(far, 4); await far.locator(".month__times .slot").nth(1).click(); await press(far, "Move to this time"); await far.getByRole("button", { name: "Move to a new time" }).waitFor();
check(await mail(visitor, "Your appointment has changed") && await mail(owner, "A client moved an appointment: First call"), "the client can move it alone, and both sides hear it");

// A request on a phone that needs a yes
const phone = await open({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }), asker = `ask-${id}@example.org`;
await phone.goto(link); await shot(phone, "meet-page-phone"); await phone.getByRole("link", { name: "Kitchen visit" }).click(); await pickDay(phone, 3); await phone.locator(".month__times .slot").nth(2).click(); await shot(phone, "meet-calendar-phone"); await phone.getByRole("button", { name: /^Continue with/ }).click();
await fill(phone, { "Your name": "Zoya", "Your email": asker, "Your address": "7 Lake View, Pune" }); await shot(phone, "meet-details-phone"); await press(phone, "Ask for this time"); await phone.getByRole("heading", { name: "Your request is sent" }).waitFor();
await me.goto(`${BASE}/app/appointments?view=requests`); await me.locator("tbody a").first().click(); await me.getByText("7 Lake View, Pune").waitFor(); await shot(me, "meet-request"); await press(me, "Accept"); await me.getByText("Booked", { exact: true }).waitFor(); check(await mail(asker, "Your appointment is booked"), "a yes sends the confirmation");
await me.goto(`${BASE}/app/appointments/calendar`); await me.locator(".plan__item").first().waitFor(); await shot(me, "meet-month");

// The button on another website
const site = createServer((_, r) => r.setHeader("Content-Type", "text/html").end(`<h1>Meera Foods</h1><p>Lunch for offices in Pune.</p><p><a href="${link}" data-clivoy>Book a time</a></p><script src="${BASE}/embed.js" async></script>`)).listen(0, "127.0.0.1");
await new Promise((r) => site.once("listening", r));
const other = await open(); await other.goto(`http://127.0.0.1:${site.address().port}/`); await other.waitForLoadState("networkidle"); await other.getByRole("link", { name: "Book a time" }).click();
const inside = other.frameLocator("dialog iframe"); await inside.getByRole("link", { name: "First call" }).click(); await inside.locator(".date:not([disabled])").first().waitFor(); await shot(other, "meet-button-window"); check(true, "the button opens the booking page inside another website");
await press(other, "Close"); await other.locator("dialog").waitFor({ state: "detached" });
const blocked = await other.evaluate((url) => new Promise((done) => { const f = document.createElement("iframe"); f.src = url; f.onload = () => { try { done(!!f.contentDocument); } catch { done(false); } }; document.body.append(f); setTimeout(() => done("no answer"), 5000); }), `${BASE}/login`);
check(!(await (await fetch(`${BASE}/login`)).headers.get("content-security-policy")).includes("frame-ancestors *") && (await (await fetch(`${BASE}/embed/meera-${id}`)).headers.get("content-security-policy")).includes("frame-ancestors *"), `only the booking page may be framed (${blocked})`); site.close();
problems.splice(0, problems.length, ...problems.filter((p) => !/frame-ancestors|Framing/i.test(p))); // the sign-in page refused on purpose, just above

// Invite a client to choose a time
await me.goto(`${BASE}/app/appointments/new`); await shot(me, "meet-new"); await me.getByText("The client chooses it").click(); await me.getByLabel("Meeting type").selectOption({ label: "First call, 30 minutes" }); await fill(me, { "Clients’ email addresses": `pick-${id}@example.org`, Message: "Let us talk about next month." }); await shot(me, "meet-invite"); await press(me, "Send the invitation"); await me.getByText("1 email is queued.").waitFor();
check((await mail(`pick-${id}@example.org`, "Choose a time: First call")).Text.includes(`${link}/first-call`), "the invited client gets the link");

// A bigger event
const g1 = `g1-${id}@example.org`, g2 = `g2-${id}@example.org`;
await me.goto(`${BASE}/app/invitations/new`); await fill(me, { Title: "Summer menu evening", Date: day(21), "Start time": "18:00", "Ends at": "21:00", Message: "Taste eight new dishes with us." }); await me.getByLabel("Where").selectOption("both"); await fill(me, { Place: "12 MG Road, Pune", "Link to the video call": "https://meet.example.com/menu" });
await more(me, "Design"); await me.locator(".chips").getByText("Bold").click(); await me.getByLabel("Orange").check(); await more(me, "Replies and guest limit"); await fill(me, { "Last day to reply": day(18), "Most people": "2" }); await me.getByLabel("Keep a waiting list when it is full").check();
await press(me, "Add a question"); await me.getByLabel("Question 1").fill("Food"); await me.getByLabel("Kind of answer").selectOption("choice"); await me.getByLabel("Answers to choose from").fill("Veg\nNot veg"); await more(me, "Reminders"); await me.locator(".chips").getByText("1 day before").click(); await me.getByLabel("Send from").waitFor(); await shot(me, "event-form");
await press(me, "Create invitation"); await me.getByRole("heading", { name: "Share the link" }).waitFor(); await me.getByLabel("Guests’ email addresses").fill(`${g1}\n${g2}`); await press(me, "Send 2 invitations"); await me.getByText("2 emails are queued.").waitFor();
const reply = async (page, email) => { const m = await mail(email, "Summer menu evening"); await page.goto(m.Text.match(/http\S+\/v\/\S+/)[0]); await page.getByText("Yes, I will come").click(); await fill(page, { "Your name": email.slice(0, 2), "Phone or email": email, "How many people": "2" }); await page.getByLabel("Veg", { exact: true }).check(); return page; };
await reply(phone, g1); await shot(phone, "event-phone"); await press(phone, "Send reply"); await phone.getByText("https://meet.example.com/menu").waitFor(); check(true, "the online link shows after a yes");
const two = await reply(await open(), g2); await shot(two, "event"); await press(two, "Send reply"); await two.getByRole("heading", { name: "You are on the waiting list" }).waitFor(); check(!(await two.content()).includes("meet.example.com/menu"), "a full event keeps a waiting list, without the link");
await me.getByRole("link", { name: "Guest list" }).click(); await me.getByText("Food: Veg").first().waitFor(); await shot(me, "event-guests"); await press(me, "Give a place"); await me.getByText("has a place now and gets an email").waitFor(); check(await mail(g2, "You have a place"), "the host gives a place");
await me.getByRole("link", { name: "Back to invitation" }).click(); await me.getByRole("link", { name: "Edit" }).click(); await me.getByLabel("Place").fill("The Garden Hall, Pune"); await press(me, "Save changes"); await me.getByRole("heading", { name: "Tell your guests about the change?" }).waitFor(); await shot(me, "event-changed"); await press(me, "Email 2 people");
check((await mail(g1, "changed")).Text.includes("Garden Hall"), "guests hear about a change"); await press(me, "Cancel event"); await press(me, "Cancel and email 2 people"); await me.getByText("You cancelled this event.").waitFor(); check(await mail(g1, "cancelled"), "guests hear that it is cancelled"); await two.reload(); await two.getByText("This event is cancelled.").waitFor();
await me.setViewportSize({ width: 390, height: 844 });
for (const p of ["appointments/settings", "appointments/settings/online", "appointments/types/new", "appointments/calendar", "invitations/new"]) { await me.goto(`${BASE}/app/${p}`); await me.waitForLoadState("networkidle"); check(await me.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${p} fits a phone`); await shot(me, `meet-${p.replaceAll("/", "-")}-phone`); }
check(problems.length === 0, `no errors in the browser ${problems.join("\n")}`);
await browser.close();
