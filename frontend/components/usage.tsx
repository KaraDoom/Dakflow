import { Note } from "@/components/ui";
import { count, date } from "@/lib/format";

export function Meter({ usage: u }: { usage: any }) {
  if (!u.plan_name) return <Note kind="error"><span>Your plan is not active, so emails cannot be sent. Contact us to renew it.</span></Note>;
  const spent = u.used + u.held;
  return <div className="stack stack--tight">
    <p><strong>{count(u.left)}</strong> left, {count(u.used)} used{u.held > 0 && `, ${count(u.held)} waiting or booked`}</p>
    <div className={`meter${u.warn ? " meter--warn" : ""}`} role="progressbar" aria-label="Emails used" aria-valuenow={u.percent} aria-valuemin={0} aria-valuemax={100}>
      <span style={{ transform: `scaleX(${Math.min(1, spent / Math.max(1, spent + u.left))})` }} /></div>
    {u.left === 0 ? <p className="help help--error">You have no emails left. Contact us to add more.</p>
      : u.warn && <p className="help">You have used {u.percent}% of your emails. Contact us to add more before they run out.</p>}
    <p className="small muted">Your next plan month starts on {date(u.period_end)}, if your plan is still active.</p>
  </div>;
}
