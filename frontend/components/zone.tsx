import { Field } from "@/components/ui";

/** One list of zones for the whole app. It comes from the server, because browsers do not agree on the names. */
export function ZoneField({ names, value, onChange, error, help }: { names: string[]; value: string; onChange: (zone: string) => void; error?: string; help?: string }) {
  const all = [...new Set([value, ...names])].sort(), areas = [...new Set(all.map((z) => z.split("/")[0]))];
  return <Field label="Time zone" error={error} help={help}><select name="timezone" value={value} onChange={(e) => onChange(e.target.value)}>
    {areas.map((area) => <optgroup key={area} label={area}>{all.filter((z) => z.split("/")[0] === area).map((z) => <option key={z} value={z}>{z === "Asia/Kolkata" ? "India" : z.split("/").slice(1).reverse().join(", ").replaceAll("_", " ") || z}</option>)}</optgroup>)}</select></Field>;
}
