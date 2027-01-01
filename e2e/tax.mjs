// Tax and GST in a real browser. Run it after phase1.mjs, which creates the customer it signs in as.
import { readFileSync } from "node:fs";
import { BASE, PASSWORD, check, mail, shot, start } from "./lib.mjs";

const { owner } = JSON.parse(readFileSync("/tmp/dakflow-e2e.json", "utf8")), { browser, open, problems } = await start();
const me = await open(), id = Date.now().toString(36), client = `tax-${id}@example.org`;
const press = (name) => me.getByRole("button", { name, exact: true }).click(), field = (name) => me.getByLabel(name, { exact: true });
const settings = async (work) => { await me.goto(`${BASE}/app/settings`); await field("Currency").waitFor(); await work(); await press("Save settings"); await me.getByText("Saved.").waitFor(); };
const total = () => me.locator("form .sheet__total").innerText(), heading = (name) => me.getByRole("heading", { name }).waitFor();
const fill = async (rate) => { await me.goto(`${BASE}/app/invoices/new`); await field("Name").fill("Tax Client"); await field("Email").fill(client); await field("Address (optional)").fill("1 Lake Road, Bengaluru"); await field("Description").fill("Design"); await me.getByLabel("Price").fill("100"); if (rate) await rate(); };

await me.goto(`${BASE}/login`); await field("Email").fill(owner); await field("Password").fill(PASSWORD); await press("Sign in"); await heading("Home");

// Plain tax, in another currency
await settings(async () => { await field("Currency").selectOption("USD"); await field("Name of your tax").fill("Sales tax"); await shot(me, "settings-usd"); });
await fill(() => field("Tax (%)").fill("8.875")); check((await total()).includes("$108.88"), "plain tax in dollars is added"); await shot(me, "invoice-form-tax");
await field("Tax is").selectOption("in"); check((await total()).includes("$100.00"), "tax already in the price keeps the total");
await press("Save and review"); await heading(/Invoice INV-/); await me.getByText("$8.15").first().waitFor(); check(true, "the saved tax is the same as in the form");

// GST
await settings(async () => { await field("Currency").selectOption("INR"); await field("GSTIN (optional)").fill("27ABCDE1234F1Z5"); await press("Save settings"); await me.getByText("One of its characters is wrong").first().waitFor();
  await field("GSTIN (optional)").fill("27ABCDE1234F1Z0"); check(await me.getByLabel("State").inputValue() === "27", "the state comes from the GSTIN"); await me.getByLabel("Show the tax breakup in the email too").check(); await shot(me, "settings-gst"); });
await fill(); check((await total()).includes("₹100.00") && await field("Client GSTIN (optional)").count() === 0, "an invoice without a rate has no tax fields");
await field("Tax type").selectOption("gst"); await field("Tax (%)").selectOption("18"); await field("HSN/SAC").fill("9983");
await press("Save and review"); await me.getByText("Place of supply is empty").first().waitFor();
await field("Client GSTIN (optional)").fill("27PQRSX5678K1ZY"); await me.getByText("CGST and SGST apply").waitFor(); await field("Place of supply").selectOption("29"); await me.getByText("IGST applies").waitFor();
check((await total()).includes("₹118.00"), "GST is added"); await shot(me, "invoice-form-gst");
await press("Save and review");
await heading(/Invoice GST\//); await shot(me, "invoice-gst"); await press("Send invoice"); await me.getByText("Accepted by server").waitFor({ timeout: 60000 });
const sent = await mail(client, "Invoice GST/"); check(/IGST: ₹18\.00/.test(sent.Text) && sent.Attachments.length === 1, "the email shows the tax when the business wants it");
const phone = await open({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }); await phone.goto(sent.Text.match(/http\S+\/i\/\S+/)[0]);
await phone.getByRole("heading", { name: "Tax Invoice" }).waitFor(); await phone.getByText("Karnataka (29)").waitFor(); await shot(phone, "client-tax-invoice-phone");
await phone.setViewportSize({ width: 1280, height: 860 }); await shot(phone, "client-tax-invoice"); check(true, "the client sees the tax invoice");

// CSV
await me.goto(`${BASE}/app/invoices/upload`); await me.getByLabel("CSV file").setInputFiles({ name: "tax.csv", mimeType: "text/csv", buffer: Buffer.from("Client,Email,Item,Price,CGST,SGST\nA,a@example.org,Work,1000,9%,9%\nB,b@example.org,Work,1000,,\nC,c@example.org,Work,1000,9,5\n") });
await me.getByText("Tax columns (optional)").waitFor(); await shot(me, "csv-tax"); await press("Check rows"); await me.getByText("CGST and SGST must have the same rate.").waitFor(); await me.getByText("₹1,180.00").waitFor(); await shot(me, "csv-tax-preview"); check(true, "CGST and SGST columns make a GST invoice");
await me.setViewportSize({ width: 390, height: 844 }); await fill(async () => { await field("Tax type").selectOption("gst"); await field("Tax (%)").selectOption("18"); }); await shot(me, "invoice-form-gst-phone"); await me.goto(`${BASE}/app/settings`); await field("Currency").waitFor(); await shot(me, "settings-phone");
check(problems.length === 0, `no errors in the browser ${problems.join("\n")}`);
await browser.close();
