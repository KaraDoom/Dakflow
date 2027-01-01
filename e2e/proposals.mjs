// Proposals in a real browser, with a client on a phone. Run it after phase2.mjs, which sets up the customer and the booking page.
import { readFileSync } from "node:fs";
import { BASE, PASSWORD, check, mail, pickDay, shot, start } from "./lib.mjs";

const { owner } = JSON.parse(readFileSync("/tmp/clivoy-e2e.json", "utf8")), { browser, open, problems } = await start();
const id = Date.now().toString(36), client = `offer-${id}@example.org`, phoneSize = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true };
const me = await open(), phone = await open(phoneSize);
const press = (p, name) => p.getByRole("button", { name, exact: true }).click(), field = (p, name) => p.getByLabel(name, { exact: true }), heading = (p, name) => p.getByRole("heading", { name }).waitFor();
const link = (m) => m.Text.match(/http\S+\/p\/\S+/)[0];
const sendIt = async () => { const at = Date.now() - 1000; await press(me, "Send proposal"); await me.getByText("Accepted by server").first().waitFor({ timeout: 90000 }); return at; };
const basics = async (title) => { await field(me, "Title").fill(title); await field(me, "Client name").fill("Ravi Traders"); await field(me, "Client email").fill(client); };

await me.goto(`${BASE}/login`); await field(me, "Email").fill(owner); await field(me, "Password").fill(PASSWORD); await press(me, "Sign in"); await heading(me, "Home");
await me.getByRole("link", { name: "Proposals" }).click(); await heading(me, "Proposals"); await me.waitForFunction(() => !document.querySelector(".bone")); await shot(me, "proposals-empty");

// 1 and 2: write one, look at it, and send it with the PDF
await me.getByRole("link", { name: "Create proposal" }).click(); await heading(me, "Create proposal");
await press(me, "Save and review"); await me.getByText("Title is empty.").first().waitFor();
await basics("Lunch for your office"); await me.getByText("Letter", { exact: true }).click(); await field(me, "Introduction (optional)").fill("Thank you for your time on the phone.\nHere is what we can cook for you.");
await field(me, "Description").fill("Lunch for 30 people"); await field(me, "Quantity").fill("10"); await me.getByRole("textbox", { name: /^Price/ }).fill("3500"); await field(me, "Tax (%)").fill("10");
await field(me, "Terms (optional)").fill("Pay within 14 days."); await shot(me, "proposal-form"); await press(me, "Save and review");
await heading(me, "Lunch for your office"); check((await me.locator(".sheet__total").innerText()).includes("₹38,500.00"), "a proposal with tax is saved as a draft"); await shot(me, "proposal-draft");
await me.getByLabel("Attach the PDF").check(); await sendIt(); const first = me.url(); await shot(me, "proposal-sent");
const sent = await mail(client, "Lunch for your office"); check(sent.Attachments.length === 1 && /View proposal/.test(sent.HTML) && sent.Text.length < 900, "a short email with the button, and the PDF because it was ticked");

// 3, 4 and 7: read, book a call, accept, and find the draft invoice
const robots = (await phone.goto(link(sent))).headers()["x-robots-tag"]; check(robots?.includes("noindex"), "search engines are told to stay away");
await heading(phone, "Lunch for your office"); await shot(phone, "proposal-phone"); await phone.screenshot({ path: "/tmp/proposal-phone-top.png" });
const [file] = await Promise.all([phone.waitForEvent("download"), phone.getByRole("link", { name: "Download PDF" }).click()]); check(readFileSync(await file.path()).subarray(0, 5).toString() === "%PDF-", "the client downloads the PDF");
await phone.getByRole("link", { name: "Answer" }).click(); await phone.getByRole("link", { name: "Book a call" }).click(); await phone.getByText("About the proposal “Lunch for your office”").waitFor();
const kind = phone.getByRole("link", { name: "Menu tasting" }); if (await kind.count()) await kind.click();
await pickDay(phone, 3); await phone.locator(".month__times .slot").first().click(); await phone.getByRole("button", { name: /^Continue with/ }).click();
check(await field(phone, "Your name").inputValue() === "Ravi Traders", "the booking page knows the proposal");
await field(phone, "Your email").fill(client); await shot(phone, "proposal-book-phone"); await press(phone, "Book this time"); await heading(phone, "You are booked");
await phone.goto(link(sent)); await press(phone, "Accept"); await press(phone, "Accept proposal"); await phone.getByText("Type your name to accept.").waitFor(); await field(phone, "Your full name").fill("Ravi Visitor-Words"); await press(phone, "Accept proposal"); await phone.getByText("Tick the box").waitFor();
await phone.getByRole("checkbox").check(); await shot(phone, "proposal-accept-phone"); await press(phone, "Accept proposal"); await heading(phone, "Thank you, your answer is saved"); await phone.getByRole("link", { name: "Book a call" }).waitFor(); await shot(phone, "proposal-accepted-phone");
const told = await mail(owner, "Proposal accepted"); check(/INV-/.test(told.Text) && !/Visitor-Words/.test(told.Text + told.HTML), "the business is emailed, without what the client typed");
await me.goto(first); await me.getByText("Accepted by Ravi Visitor-Words").waitFor(); await heading(me, "Calls"); await shot(me, "proposal-accepted");
await me.getByRole("heading", { name: "Calls" }).locator("xpath=following-sibling::ul[1]").getByRole("link").first().click(); await me.getByRole("link", { name: "Lunch for your office" }).waitFor(); await me.goto(first);
await me.getByRole("link", { name: /^INV-/ }).click(); await heading(me, /^Invoice INV-/); await me.getByText("₹38,500.00").first().waitFor(); await me.getByRole("button", { name: "Send invoice" }).waitFor(); check(true, "one draft invoice with the same total, and the call is linked");

// 1b and 6: upload a PDF, decline it, and send a new version
await me.goto(`${BASE}/app/proposals/upload`); const pdf = readFileSync(new URL("./files/proposal.pdf", import.meta.url)), pick = (name, mimeType, buffer) => field(me, "PDF file").setInputFiles({ name, mimeType, buffer });
await pick("page.html", "text/html", Buffer.from("<html><script>1</script></html>")); await basics("Kitchen work"); await me.getByLabel(/^Total/).fill("84000"); await press(me, "Upload and review"); await me.getByText("not a PDF").first().waitFor(); await shot(me, "proposal-upload");
await pick("offer.pdf", "application/pdf", pdf); await press(me, "Upload and review"); await me.getByRole("img", { name: "Kitchen work, page 2 of 2" }).waitFor(); check(true, "an HTML file is refused and a PDF is shown as pages"); await shot(me, "proposal-uploaded");
await sendIt(); const second = me.url(), old = link(await mail(client, "Kitchen work"));
await phone.goto(old); await heading(phone, "Kitchen work"); check(await phone.getByRole("img", { name: /page 1 of 2/ }).evaluate((x) => x.complete && x.naturalWidth > 1000), "the pages show on a phone"); await shot(phone, "proposal-pdf-phone");
await press(phone, "Decline"); await field(phone, "Reason (optional)").fill("Too expensive for us."); await press(phone, "Decline proposal"); await heading(phone, "Your answer is saved"); await shot(phone, "proposal-declined-phone");
await me.goto(second); await me.getByText("Reason: Too expensive for us.").waitFor(); await press(me, "Make a new version"); await me.waitForURL(/edit/); await me.getByLabel(/^Total/).fill("70000"); await press(me, "Save changes"); await heading(me, "Kitchen work");
const at = await sendIt(), next = link(await mail(client, "Kitchen work", at)); await phone.goto(old); await heading(phone, "This proposal was replaced"); await shot(phone, "proposal-replaced-phone"); check(next !== old, "the new version has a new link, and the old one says it was replaced");
await phone.goto(next); await press(phone, "Accept"); await field(phone, "Your full name").fill("Ravi"); await phone.getByRole("checkbox").check(); await press(phone, "Accept proposal"); await heading(phone, "Thank you, your answer is saved");
await me.goto(second); await me.getByText("Check the tax before you send it.").waitFor(); await shot(me, "proposal-versions"); await me.getByRole("link", { name: /^INV-|^GST/ }).click(); await me.getByText("does not know its tax").waitFor(); await shot(me, "proposal-invoice-tax"); check(await me.getByRole("button", { name: "Send invoice" }).count() === 0, "its invoice cannot be sent before the tax check");
await me.getByRole("link", { name: "Edit" }).click(); await field(me, "Tax (%)").fill("10"); check(await field(me, "Tax is").inputValue() === "in" && (await me.locator("form .sheet__total").innerText()).includes("₹70,000.00"), "added tax is a part of the agreed total"); await press(me, "Save changes");
await me.getByLabel("I have checked the tax.").click(); await me.getByRole("button", { name: "Send invoice" }).waitFor();
await me.goto(`${BASE}/app/proposals`); await me.locator("tbody tr").nth(1).waitFor(); await shot(me, "proposals"); await me.goto(`${BASE}/app/emails`); await me.getByRole("link", { name: "Proposal: Kitchen work" }).first().waitFor(); check(true, "sent emails show the proposal");
await me.setViewportSize({ width: 390, height: 844 }); for (const [p, name] of [["proposals", "list"], ["proposals/new", "form"], [second.split("/app/")[1], "details"]]) { await me.goto(`${BASE}/app/${p}`); await me.locator("h1").waitFor(); await me.waitForFunction(() => !document.querySelector(".bone")); await shot(me, `proposals-${name}-phone`); }
check(problems.length === 0, `no errors in the browser ${problems.join("\n")}`);
await browser.close();
