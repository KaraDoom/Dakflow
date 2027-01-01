"use client";
import { useRef, useState } from "react";
import { Button, Field } from "@/components/ui";
import { count } from "@/lib/format";

const FOUND = /[^\s,;:<>()"'[\]]+@[^\s,;:<>()"'[\]]+\.[^\s,;:<>()"'[\]]+/g;
export const people = (text: string) => new Set(text.toLowerCase().split(/[\s,;]+/).filter(Boolean)).size;

/** Many email addresses: typed, pasted, or taken from any column of a file. The file stays in the browser. */
export function Addresses({ label, value, onChange, error }: { label: string; value: string; onChange: (v: string) => void; error?: string }) {
  const input = useRef<HTMLInputElement>(null), [note, setNote] = useState("");
  const add = async (file?: File) => {
    if (!file) return;
    const text = file.size > 2_000_000 ? "\0" : await file.text(), found = [...new Set((text.match(FOUND) ?? []).map((x) => x.toLowerCase().replace(/\.+$/, "")))];
    if (text.includes("\0")) setNote("This file cannot be read. In Excel or Google Sheets, save it as CSV first.");
    else if (!found.length) setNote("There are no email addresses in this file.");
    else { onChange([value.trim(), ...found].filter(Boolean).join("\n")); setNote(`${count(found.length)} ${found.length === 1 ? "address" : "addresses"} added from ${file.name}.`); }
  };
  return <div className="stack stack--tight">
    <Field label={label} help="One on each line, or with commas. Up to 500 at a time. Each person gets their own email and does not see the others." error={error}><textarea rows={5} value={value} onChange={(e) => { onChange(e.target.value); setNote(""); }} /></Field>
    <div className="row"><Button onClick={() => input.current?.click()}>Add from a file</Button><input ref={input} type="file" accept=".csv,.txt,text/csv,text/plain" hidden aria-label="File with email addresses" onChange={(e) => { add(e.target.files?.[0]); e.target.value = ""; }} />
      <span className="small muted" role="status">{note || "A CSV file, for example from Excel or your contacts."}</span></div></div>;
}

/** What happened to a list that was just sent. */
export function queuedText(r: { queued: number; already: number; blocked: number }) {
  const skipped = [r.already && `${count(r.already)} already had it`, r.blocked && `${count(r.blocked)} opted out or bounced before`].filter(Boolean).join(", ");
  return `${count(r.queued)} ${r.queued === 1 ? "email is" : "emails are"} queued.${skipped ? ` Left out: ${skipped}.` : ""}`;
}
