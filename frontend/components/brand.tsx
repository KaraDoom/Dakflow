"use client";
import { useId } from "react";

const COLORS = [["#1f6f54", "Green"], ["#1f5fa8", "Blue"], ["#6b3fa0", "Violet"], ["#b3324b", "Red"], ["#b4540a", "Orange"], ["#0f6e78", "Teal"]];

/** Light text on a dark color and dark text on a light one, by the WCAG contrast. */
function light(color: string) {
  const [r, g, b] = [1, 3, 5].map((n) => { const v = parseInt(color.slice(n, n + 2), 16) / 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.3;
}
/** Buttons, chosen days and headers inside use the color of the business. */
export const brand = (color?: string) => color ? { "--color-board": color, "--color-board-type": light(color) ? "var(--color-ink)" : "var(--color-cotton)" } as React.CSSProperties : undefined;

export function ColorField({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  const name = useId(), own = !!value && !COLORS.some(([c]) => c === value);
  return <fieldset className="field"><legend>{label}</legend><div className="colors">
    {[["", "Black"], ...COLORS].map(([c, t]) => <label key={t} className="color" title={t}><input type="radio" name={name} checked={value === c} aria-label={t} onChange={() => onChange(c)} /><span style={{ background: c || "var(--color-ink)" }} /></label>)}
    <label className="color color--own"><input type="color" aria-label="Another color" value={value || "#22201f"} data-on={own} onChange={(e) => onChange(e.target.value)} />Another color</label></div></fieldset>;
}
