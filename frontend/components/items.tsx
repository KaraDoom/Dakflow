"use client";
import { useState } from "react";
import { TaxSums } from "@/components/sheet";
import { Button, Field } from "@/components/ui";
import { fromPaise, lineTotal, money, symbol } from "@/lib/format";
import { placeOf, rate, STATE_LIST, workOut } from "@/lib/tax";

type Item = { description: string; quantity: string; unit_price: string; tax_rate: string; hsn: string };
const blank: Item = { description: "", quantity: "1", unit_price: "", tax_rate: "", hsn: "" };
type Wrong = (field: string) => string | undefined;

/** The items and tax of an invoice or a proposal. `biz` is the answer of /settings. */
export function useItems(biz: any, start?: any) {
  const canGst = !!biz.gstin && biz.currency === "INR", [type, setType] = useState<string>(canGst ? start?.tax_type || biz.default_tax : "tax"), gst = type === "gst";
  const [tax, setTax] = useState(() => ({ client_tax_id: start?.client_tax_id ?? "", place_of_supply: start && start.place_of_supply !== start.client_tax_id?.slice(0, 2) ? start.place_of_supply : "", reverse_charge: start?.reverse_charge ?? false, prices_include_tax: start?.prices_include_tax ?? false }));
  const [items, setItems] = useState<Item[]>(start?.items.map((i: any) => ({ description: i.description, quantity: i.quantity.includes(".") ? i.quantity.replace(/\.?0+$/, "") : i.quantity, unit_price: i.unit_price, tax_rate: !i.tax_rate || i.tax_rate === "0" ? "" : i.tax_rate, hsn: i.hsn ?? "" })) ?? [blank]);
  const choose = (v: string) => { setType(v); if (v === "gst") setItems(items.map((i) => biz.gst_rates.includes(i.tax_rate) ? i : { ...i, tax_rate: "" })); };
  return { biz, canGst, type, gst, choose, tax, setTax, items, setItems, result: workOut(biz, { ...tax, tax_type: type, items }), taxed: items.some((i) => rate(i.tax_rate) !== 0n),
    body: { ...tax, tax_type: type, items: items.map((i) => ({ hsn: gst ? i.hsn : "", tax_rate: i.tax_rate, description: i.description, quantity: i.quantity.trim(), unit_price: i.unit_price.trim() })) } };
}
type Items = ReturnType<typeof useItems>;

export function ItemFields({ of: { biz, canGst, type, gst, choose, items, setItems, result }, wrong }: { of: Items; wrong: Wrong }) {
  const cash = (v: string) => money(v, biz.currency);
  const change = (n: number, k: keyof Item, v: string) => setItems(items.map((x, i) => i === n ? { ...x, [k]: v } : x));
  const sums = items.map((i) => lineTotal(i.quantity, i.unit_price));
  return <section className="stack">
    <h2>Items</h2>
    {canGst && <div className="two"><Field label="Tax type" error={wrong("tax_type")}><select value={type} onChange={(e) => choose(e.target.value)}><option value="tax">{biz.tax_name}</option><option value="gst">GST (CGST, SGST or IGST)</option></select></Field></div>}
    <div className={`items${gst ? " items--gst" : ""}`}>{items.map((item, n) => <div className="item" key={n} role="group" aria-label={`Item ${n + 1}`}>
      <Field label="Description" error={wrong(`items.${n}.description`)}><input value={item.description} onChange={(e) => change(n, "description", e.target.value)} /></Field>
      <Field label="Quantity" error={wrong(`items.${n}.quantity`)}><input inputMode="decimal" value={item.quantity} onChange={(e) => change(n, "quantity", e.target.value)} /></Field>
      {gst && <Field label="HSN/SAC" error={wrong(`items.${n}.hsn`)}><input inputMode="numeric" value={item.hsn} onChange={(e) => change(n, "hsn", e.target.value)} /></Field>}
      <Field label={`Price (${symbol(biz.currency).trim()})`} error={wrong(`items.${n}.unit_price`)}><input inputMode="decimal" value={item.unit_price} onChange={(e) => change(n, "unit_price", e.target.value)} /></Field>
      <Field label="Tax (%)" error={wrong(`items.${n}.tax_rate`)}>{gst
        ? <select value={item.tax_rate} onChange={(e) => change(n, "tax_rate", e.target.value)}><option value="">0</option>{biz.gst_rates.filter((r: string) => r !== "0").map((r: string) => <option key={r}>{r}</option>)}</select>
        : <input inputMode="decimal" placeholder="0" value={item.tax_rate} onChange={(e) => change(n, "tax_rate", e.target.value)} />}</Field>
      <span className="item__sum fig" aria-label="Amount">{sums[n] === null ? "" : cash(fromPaise(sums[n]!))}</span>
      <Button aria-label={`Remove item ${n + 1}`} disabled={items.length === 1} onClick={() => setItems(items.filter((_, i) => i !== n))}>
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" /></svg></Button>
    </div>)}</div>
    <div className="row row--between"><Button disabled={items.length >= 100} onClick={() => setItems([...items, blank])}>Add item</Button>
      <div className="stack stack--tight">{result.tax && <TaxSums tax={result.tax} currency={biz.currency} />}
        <p className="sheet__total"><span>Total</span><span aria-live="polite">{cash(result.total)}</span></p></div></div>
  </section>;
}

/** Only shown when an item has tax. */
export function TaxFields({ of: { biz, gst, tax: f, setTax: setF, taxed }, wrong }: { of: Items; wrong: Wrong }) {
  if (!taxed) return null;
  return <section className="form">
    <h2>Tax details</h2>
    <div className="two">
      <Field label="Tax is" error={wrong("prices_include_tax")}><select value={f.prices_include_tax ? "in" : "on"} onChange={(e) => setF({ ...f, prices_include_tax: e.target.value === "in" })}><option value="on">Added to the amounts above</option><option value="in">Already in the amounts above</option></select></Field>
      <Field label={gst ? "Client GSTIN" : "Client tax number"} optional error={wrong("client_tax_id")}><input name="client_tax_id" value={f.client_tax_id} onChange={(e) => setF({ ...f, client_tax_id: e.target.value })} autoComplete="off" autoCapitalize="characters" /></Field>
    </div>
    {gst && <><Field label="Place of supply" error={wrong("place_of_supply")} help={placeOf(f) ? placeOf(f) === biz.state_code ? "Your own state, so CGST and SGST apply." : "Another state, so IGST applies." : "The state where the client gets the goods or service."}>
        <select value={placeOf(f)} onChange={(e) => setF({ ...f, place_of_supply: e.target.value })}><option value="">Choose a state</option>{STATE_LIST.map(([code, name]) => <option key={code} value={code}>{name}</option>)}</select></Field>
      <label className="check"><input type="checkbox" checked={f.reverse_charge} onChange={(e) => setF({ ...f, reverse_charge: e.target.checked })} /><span>Reverse charge: the client pays the tax to the government, so it is not added to the total.</span></label></>}
  </section>;
}
