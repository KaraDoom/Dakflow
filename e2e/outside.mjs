// Connecting Google, Outlook and Zoom. A small server here plays all three, so nothing goes to the real companies. Run after phase2.mjs in the
// same business, on an app that was started with OUTSIDE_TEST_URL=http://localhost:9099.
import { createServer } from "node:http";
import { readFileSync } from "node:fs";
import { BASE, PASSWORD, check, mail, shot, start, totp } from "./lib.mjs";

const events = {}, zooms = {}; let busy = [], yes = true;
const world = createServer(async (q, r) => {
  let body = ""; for await (const part of q) body += part;
  const url = new URL(q.url, "http://x"), path = url.pathname, id = path.split("/").pop(), say = (code, d) => { r.writeHead(code, { "Content-Type": "application/json" }); r.end(d ? JSON.stringify(d) : ""); };
  if (/\/(auth|authorize)$/.test(path)) { const back = new URL(url.searchParams.get("redirect_uri")); back.searchParams.set("state", url.searchParams.get("state")); back.searchParams.set(...(yes ? ["code", "abc"] : ["error", "access_denied"])); r.writeHead(302, { Location: String(back) }); return r.end(); }
  if (path.endsWith("/token")) return body.includes("a-test-from-the-admin-panel") ? say(400, { error: body.includes("wrong") ? "invalid_client" : "invalid_grant" })
    : say(200, { access_token: "a", refresh_token: "b", expires_in: 3600, id_token: `x.${Buffer.from('{"email":"meera@gmail.example"}').toString("base64url")}.y`, scope: path.includes("zoom") ? "meeting:write:meeting meeting:update:meeting meeting:delete:meeting user:read:user" : "https://www.googleapis.com/auth/calendar.events.owned https://www.googleapis.com/auth/calendar.freebusy" });
  if (path.endsWith("/revoke")) return say(200, {});
  if (path.endsWith("/users/me")) return say(200, { email: "meera@zoom.example" });
  if (path.endsWith("/freeBusy")) return say(200, { calendars: { primary: { busy } } });
  const store = path.includes("zoom") ? zooms : events, d = body ? JSON.parse(body) : {};
  if (q.method === "POST") { const key = d.id ?? String(8000 + Object.keys(zooms).length); store[key] = d; return say(200, { id: key, join_url: `https://zoom.example/j/${key}` }); }
  if (!store[id]) return say(404, {});
  if (q.method === "DELETE") { delete store[id]; return say(204); }
  Object.assign(store[id], d); return say(200, { id });
}).listen(9099);

const { browser, open, problems } = await start(), { owner, secret, adminEmail } = JSON.parse(readFileSync("/tmp/clivoy-e2e.json", "utf8"));
const press = (p, name) => p.getByRole("button", { name, exact: true }).click(), until = async (test, what) => { for (let i = 0; i < 120 && !test(); i++) await new Promise((r) => setTimeout(r, 500)); check(test(), what); };
const admin = await open(), me = await open(), id = Date.now().toString(36), client = `zoe-${id}@example.org`;

// The admin saves the keys
await admin.goto(`${BASE}/admin/login`); await admin.getByLabel("Email").fill(adminEmail); await admin.getByLabel("Password").fill(PASSWORD); await press(admin, "Continue");
for (let i = 0; i < 8; i++) { await admin.getByLabel("Code").fill(totp(secret)); await press(admin, "Sign in"); if (await admin.getByRole("heading", { name: "Admin home" }).waitFor({ timeout: 5000 }).then(() => true, () => false)) break; }
await admin.goto(`${BASE}/admin/set-up`);
const google = admin.locator("form", { hasText: "Google Calendar and Meet" }), zoom = admin.locator("form", { hasText: "Lets customers get a new Zoom meeting" });
await google.getByLabel("Client ID").fill("123.apps.googleusercontent.com"); await google.getByLabel("Client secret").fill("wrong"); await press(google, "Save and test"); await google.getByText("These keys are not known there").first().waitFor();
await google.getByLabel("Client secret").fill("right-key"); await press(google, "Save and test"); await google.getByText("Customers can now connect").waitFor();
await zoom.getByLabel("Client ID").fill("zoom-client"); await zoom.getByLabel("Client secret").fill("right-key"); await press(zoom, "Save and test"); await zoom.getByText("Customers can now connect").waitFor(); await shot(admin, "outside-set-up");
check(await admin.getByText(`${BASE}/api/connections/zoom/callback`).count() === 1, "the admin saves keys that work, and sees the address to copy");

// The business connects
await me.goto(`${BASE}/login`); await me.getByLabel("Email").fill(owner); await me.getByLabel("Password").fill(PASSWORD); await press(me, "Sign in"); await me.getByRole("heading", { name: "Home" }).waitFor();
const there = `${BASE}/app/appointments/settings/connections`; await me.goto(there); await me.getByRole("button", { name: "Connect Zoom" }).waitFor(); await shot(me, "outside-empty");
check(await me.getByRole("button", { name: "Connect Outlook" }).count() === 0, "what the admin has not set up is not offered");
yes = false; await press(me, "Connect Google Calendar"); await me.getByText("you did not say yes").waitFor(); yes = true;
await press(me, "Connect Google Calendar"); await me.getByText("Google Calendar is connected").waitFor(); await me.getByText("meera@gmail.example").waitFor();
await press(me, "Connect Zoom"); await me.getByText("Zoom is connected").waitFor(); await shot(me, "outside-connected");
check(await me.getByText("meera@zoom.example").count() === 1, "the business connects both accounts");
await until(() => Object.keys(events).length > 0, "appointments from before go into the calendar");

// A meeting type with a new link each time
const type = `Zoom talk ${id}`;
await me.goto(`${BASE}/app/appointments/types/new`); await me.getByLabel("Name", { exact: true }).fill(type); await me.getByLabel("Phone call").uncheck(); await me.getByLabel("Video call").check(); await me.getByLabel("Video link").selectOption("zoom"); await shot(me, "outside-type"); await press(me, "Add meeting type"); await me.getByText(type).waitFor();
await me.goto(`${BASE}/app/appointments/new`); await me.getByLabel("Meeting type").selectOption({ label: await me.locator("option", { hasText: type }).first().textContent() });
const day = new Date(Date.now() + 12 * 864e5).toISOString().slice(0, 10);
const made = await me.evaluate(async ({ type, client, day }) => { const c = await (await fetch("/api/calendar")).json(), a = await (await fetch("/api/email-accounts")).json(), s = c.services.find((x) => x.name === type);
  return (await (await fetch("/api/appointments", { method: "POST", headers: { "Content-Type": "application/json", "X-Clivoy": "1" }, body: JSON.stringify({ key: `zoom-${client}`, service_id: s.id, start: `${day}T21:00:00+05:30`, smtp_account_id: c.smtp_account_id ?? (a.rows ?? a)[0].id, client_name: "Zoe", client_email: client }) })).json()); }, { type, client, day });
await until(() => Object.values(zooms).length === 1, "Zoom gets one meeting"); await until(() => Object.values(events).some((e) => e.location?.includes("zoom.example")), "the calendar event has the Zoom link");
check((await mail(client, "is confirmed")).Text.includes("https://zoom.example/j/"), "the first email already has the new link");
await me.goto(`${BASE}/app/appointments/${made.id}`); await me.getByRole("link", { name: /zoom\.example/ }).waitFor(); await shot(me, "outside-appointment");
await press(me, "Cancel appointment"); await press(me, "Cancel and email the client"); await until(() => Object.keys(zooms).length === 0, "cancelling removes the Zoom meeting");

// In use, so it stays; then it goes
await me.goto(there); const part = me.getByRole("region", { name: "Zoom" }); await press(part, "Disconnect"); await part.getByRole("button", { name: "Disconnect" }).last().click(); await part.getByText("Change them first").waitFor();
await me.goto(`${BASE}/app/appointments/settings`); await me.locator("li", { hasText: type }).getByRole("button", { name: "Remove" }).click(); await me.locator("li", { hasText: type }).getByRole("button", { name: "Remove" }).last().click(); await me.getByText(type).waitFor({ state: "detached" });
await me.goto(there); for (const name of ["Zoom", "Google Calendar"]) { const one = me.getByRole("region", { name }); await press(one, "Disconnect"); await one.getByRole("button", { name: "Disconnect" }).last().click(); await me.getByRole("button", { name: `Connect ${name}` }).waitFor(); }
check(true, "an account in use cannot be disconnected, and others can");

await me.setViewportSize({ width: 390, height: 844 }); await me.goto(there); await me.getByRole("button", { name: "Connect Zoom" }).waitFor(); await shot(me, "outside-phone");
check(!problems.length, `no errors in the browser ${problems.join("; ")}`); await browser.close(); world.close(); world.closeAllConnections();
