// The email account form, unblocking an address after a bounce, and sending a confirmation again. Run after phase2.mjs.
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { BASE, PASSWORD, check, mail, mails, shot, start } from "./lib.mjs";

const { browser, open, problems } = await start();
const { owner } = JSON.parse(readFileSync("/tmp/clivoy-e2e.json", "utf8"));
const press = (page, name) => page.getByRole("button", { name, exact: true }).click();
const me = await open();
await me.goto(`${BASE}/login`); await me.getByLabel("Email").fill(owner); await me.getByLabel("Password").fill(PASSWORD);
await press(me, "Show"); check(await me.getByLabel("Password").getAttribute("type") === "text", "the password can be shown while typing");
await press(me, "Hide"); await press(me, "Sign in"); await me.getByRole("heading", { name: "Home" }).waitFor();

await me.goto(`${BASE}/app/email-accounts/new`); await me.getByLabel("From email").fill("me@shop.example.org");
const provider = me.getByLabel("Email provider"), value = (label) => me.getByLabel(label, { exact: true }).inputValue();
await provider.selectOption({ label: "SendGrid" });
check(await value("Server") === "smtp.sendgrid.net" && await value("Username") === "apikey", "SendGrid fills in its server and username"); await shot(me, "email-account-sendgrid");
await provider.selectOption({ label: "Gmail or Google Workspace" }); await me.getByText("16-character app password").waitFor();
check(await value("Username") === "me@shop.example.org", "a mailbox uses the address as the username");
await provider.selectOption({ label: "Web hosting email (cPanel)" });
check(await value("Server") === "mail.shop.example.org" && await me.getByText("app password").count() === 0, "hosting email gets its own help"); 
await me.getByLabel("Connect the inbox").check(); check(await value("Inbox server (IMAP)") === "mail.shop.example.org", "the inbox server is filled in too"); await shot(me, "email-account-cpanel");

// An appointment whose confirmation comes back
const to = `bounce-${Date.now().toString(36)}@example.org`, day = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(Date.now() + 12 * 864e5);
await me.goto(`${BASE}/app/appointments/new`); await me.getByLabel("Date").fill(day); await me.getByLabel("Start time").fill("11:00");
await me.getByLabel("Name", { exact: true }).fill("Bounce test"); await me.getByLabel("Email", { exact: true }).fill(to); await press(me, "Book and email the client");
await me.getByRole("heading", { name: "Emails" }).waitFor(); await mail(to, "Your appointment is booked");
await me.getByText("Accepted by server").waitFor();
execFileSync("python", ["-c", `
from sqlalchemy import select
from app.bounces import Bounce, apply
from app.db import system_session
from app.models import Send
with system_session() as s: x = s.scalar(select(Send).where(Send.to_email == "${to}", Send.kind == "booking")); s.expunge(x)
apply(x.business_id, Bounce(x.id, "hard", "5.1.1 smtp; 550 No such user"))`], { cwd: "../backend", stdio: "inherit" });
await me.reload(); await me.getByText("No such user").waitFor(); check(await me.getByRole("button", { name: "Send confirmation again" }).count() === 0, "a blocked address gets nothing"); await shot(me, "appointment-bounced");
await press(me, "Unblock this address"); await press(me, "Yes, unblock it");
await press(me, "Send confirmation again"); await press(me, "Send it");
await me.getByText("Accepted by server").waitFor(); check(await mails(to) === 2, "the confirmation goes out again"); await shot(me, "appointment-sent-again");
check(problems.length === 0, `no browser errors ${problems.join(" ")}`);
await browser.close();
