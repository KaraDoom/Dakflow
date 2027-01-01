"use client";
import { Button, Field } from "@/components/ui";

export type Question = { id: string; label: string; kind: string; options: string[]; required: boolean };
export type Answers = Record<string, string | string[]>;
const KINDS = [["text", "Short answer"], ["long", "Long answer"], ["choice", "Choose one"], ["many", "Choose several"]];
const MOST = 15;

/** The questions, answered by a visitor. */
export function Ask({ questions, value, onChange, error }: { questions: Question[]; value: Answers; onChange: (v: Answers) => void; error?: { field?: string; message: string } | null }) {
  return <>{questions.map((q) => {
    const wrong = error?.field === `answers.${q.id}` ? error.message : undefined, set = (v: string | string[]) => onChange({ ...value, [q.id]: v }), now = value[q.id] ?? "";
    if (q.kind === "choice" || q.kind === "many") {
      const picked = Array.isArray(now) ? now : now ? [now] : [];
      return <fieldset key={q.id} className="field" aria-describedby={wrong ? `${q.id}-h` : undefined}><legend>{q.label}{!q.required && <span className="opt"> (optional)</span>}</legend>
        {q.options.map((o) => <label key={o} className="check"><input type={q.kind === "many" ? "checkbox" : "radio"} name={`q-${q.id}`} checked={picked.includes(o)}
          onChange={(e) => set(q.kind === "choice" ? o : e.target.checked ? [...picked, o] : picked.filter((x) => x !== o))} /><span>{o}</span></label>)}
        {wrong && <p id={`${q.id}-h`} className="help help--error">{wrong}</p>}</fieldset>;
    }
    const field = { name: `q-${q.id}`, value: now as string, onChange: (e: any) => set(e.target.value) };
    return <Field key={q.id} label={q.label} optional={!q.required} error={wrong}>{q.kind === "long" ? <textarea {...field} rows={4} maxLength={2000} /> : <input {...field} maxLength={300} autoComplete="off" />}</Field>;
  })}</>;
}

/** Answers that were given, for the business only. */
export function Given({ answers }: { answers: { id: string; label: string; answer: string }[] }) {
  return <dl className="facts">{answers.map((a) => <div key={a.id}><dt>{a.label}</dt><dd className="lines">{a.answer}</dd></div>)}</dl>;
}

const fresh = () => Array.from(crypto.getRandomValues(new Uint8Array(6)), (b) => (b % 36).toString(36)).join("");
/** Blank rows are left out when saving. */
export const readyQuestions = (rows: (Question & { text?: string })[]) => rows.filter((q) => q.label.trim()).map(({ text, ...q }) => ({ ...q, options: text === undefined ? q.options : text.split("\n").map((x) => x.trim()).filter(Boolean) }));

export function QuestionsEditor({ value, onChange, known }: { value: (Question & { text?: string })[]; onChange: (v: Question[]) => void; known: string }) {
  const change = (n: number, part: Partial<Question & { text: string }>) => onChange(value.map((q, i) => i === n ? { ...q, ...part } : q));
  return <div className="stack stack--tight"><p className="label">Questions</p><p className="help">{known}</p>
    {value.length > 0 && <ol className="asks">{value.map((q, n) => <li key={q.id} className="stack stack--tight">
      <div className="two"><Field label={`Question ${n + 1}`}><input value={q.label} maxLength={200} autoComplete="off" onChange={(e) => change(n, { label: e.target.value })} /></Field>
        <Field label="Kind of answer"><select value={q.kind} onChange={(e) => change(n, { kind: e.target.value })}>{KINDS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></Field></div>
      {(q.kind === "choice" || q.kind === "many") && <Field label="Answers to choose from" help="One on each line."><textarea rows={3} value={q.text ?? q.options.join("\n")} onChange={(e) => change(n, { text: e.target.value })} /></Field>}
      <div className="row row--between"><label className="check"><input type="checkbox" checked={q.required} onChange={(e) => change(n, { required: e.target.checked })} /><span>Must be answered</span></label>
        <Button onClick={() => onChange(value.filter((_, i) => i !== n))}>Remove question</Button></div></li>)}</ol>}
    {value.length < MOST && <div><Button onClick={() => onChange([...value, { id: fresh(), label: "", kind: "text", options: [], required: false }])}>Add a question</Button></div>}</div>;
}
