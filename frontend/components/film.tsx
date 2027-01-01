"use client";
import { useEffect, useRef } from "react";
import Link from "@/components/link";

/* The home page's opening: one sheet of paper that you follow while you scroll. It leaves its envelope as a proposal,
 * turns into a booking, then an invoice, and ends paid. Without JavaScript, or with reduced motion, the same parts
 * are an ordinary page, one below the other. Only transform and opacity change, so phones keep up. */

const clamp = (v: number) => Math.min(1, Math.max(0, v));
const soft = (v: number) => v * v * (3 - 2 * v);
/** How far t is between a and b, from 0 to 1, with a soft start and end. */
const part = (t: number, a: number, b: number) => soft(clamp((t - a) / (b - a)));
/** In between a and b, out between c and d. */
const during = (t: number, a: number, b: number, c: number, d: number) => part(t, a, b) * (1 - part(t, c, d));

const LENGTH = 5.4; // screens of scrolling
const STOPS = [["Proposal", 1.45], ["Booking", 2.6], ["Invoice", 3.8], ["Paid", 4.9]] as const;
const DAYS = ["Mon 11", "Tue 12", "Wed 13"], TIMES = ["10:00 am", "11:30 am", "2:00 pm", "4:30 pm"];

export function Film() {
  const root = useRef<HTMLElement>(null);

  useEffect(() => {
    const film = root.current!, calm = matchMedia("(prefers-reduced-motion: reduce)");
    const get = (name: string) => film.querySelector<HTMLElement>(`[data-film="${name}"]`)!;
    const stage = get("stage"), el = Object.fromEntries(["sky1", "sky2", "sky3", "back", "flap", "front", "proposal", "booking", "invoice", "accepted", "slot", "remind", "paid", "t0", "t1", "t2", "t3", "t4", "rail", "fill"].map((n) => [n, get(n)]));
    const rows = [...film.querySelectorAll<HTMLElement>("[data-row]")], stops = [...film.querySelectorAll<HTMLElement>("[data-stop]")];
    let frame = 0, shown = -1, W = 0, H = 0, wide = true, size = 1, px = 0, py = 0, tx = 0, ty = 0;

    const measure = () => {
      W = stage.clientWidth; H = stage.clientHeight; wide = W > 900;
      size = wide ? Math.min((H * 0.8) / 540, (W * 0.42) / 420, 1.25) : Math.min((H * 0.5) / 540, (W * 0.86) / 420);
      shown = -1; ask();
    };
    const put = (e: HTMLElement, transform: string, opacity = 1) => { e.style.transform = transform; e.style.opacity = String(opacity); e.style.visibility = opacity < 0.01 ? "hidden" : "visible"; };

    const draw = (t: number) => {
      const cx = W * (wide ? 0.725 : 0.5), cy = H * (wide ? 0.49 : 0.66), tilt = `rotateY(${tx * 7}deg) rotateX(${-ty * 5}deg)`;
      // The envelope opens, the paper rises out of it, and the envelope drops away.
      const open = part(t, 0.06, 0.36), rise = part(t, 0.3, 0.72), grow = part(t, 0.62, 1.05), drop = part(t, 0.6, 1.02);
      const es = wide ? Math.min(size * 1.12, (W * 0.45) / 560) : size * 0.88, ey = cy + H * 0.08 + drop * H * 1.05;
      const box = `translate3d(${cx}px, ${ey}px, 0) translate(-50%, -50%) rotate(${-4 + 4 * open}deg) scale(${es})`;
      put(el.back, box); put(el.front, box);
      el.flap.style.zIndex = open > 0.5 ? "1" : "4";
      put(el.flap, `${box} perspective(1200px) translateY(-50%) rotateX(${open * 180}deg) translateY(50%)`);
      el.flap.style.setProperty("--in", open > 0.5 ? "1" : "0");

      const py0 = cy + H * 0.08 + es * 6, peak = cy - es * 190;
      const y = py0 + (peak - py0) * rise + (cy - peak) * grow, s = es * 0.56 + (size - es * 0.56) * grow;
      const at = (turn: number, lean: number) => `translate3d(${cx}px, ${y}px, 0) translate(-50%, -50%) perspective(1500px) ${tilt} rotateY(${turn}deg) rotate(${lean}deg) scale(${s})`;
      // Each turn of the paper shows its next side halfway.
      const a = part(t, 1.85, 2.2), b = part(t, 3.0, 3.35), out = part(t, 5.05, 5.4);
      put(el.proposal, at(a * 180, -1.5 * grow), a < 0.5 ? 1 : 0);
      put(el.booking, at(a < 1 ? a * 180 - 180 : b * 180, 1.5), a >= 0.5 && b < 0.5 ? 1 : 0);
      put(el.invoice, at(b * 180 - 180, -1.5 - out * 3), b >= 0.5 ? 1 : 0);

      const stamp = (e: HTMLElement, from: number) => { const v = part(t, from, from + 0.12); put(e, `rotate(-9deg) scale(${1.9 - 0.9 * v})`, v); };
      stamp(el.accepted, 1.42); stamp(el.paid, 4.3);
      put(el.slot, `scale(${0.9 + 0.1 * part(t, 2.42, 2.52)})`, part(t, 2.42, 2.52));
      put(el.remind, `translateY(${(1 - part(t, 2.56, 2.72)) * 24}px)`, part(t, 2.56, 2.72));
      rows.forEach((r, n) => { const v = part(t, 3.3 + n * 0.09, 3.44 + n * 0.09); put(r, `translateX(${(1 - v) * 28}px)`, v); });

      const words = (e: HTMLElement, v: number, leaving: number) => put(e, `translate3d(0, ${(1 - v) * (leaving > 0 ? -44 : 44)}px, 0)`, v);
      words(el.t0, 1 - part(t, 0.3, 0.55), 1);
      words(el.t1, during(t, 0.92, 1.14, 1.72, 1.9), part(t, 1.72, 1.9));
      words(el.t2, during(t, 2.12, 2.32, 2.86, 3.04), part(t, 2.86, 3.04));
      words(el.t3, during(t, 3.26, 3.46, 4.0, 4.16), part(t, 4.0, 4.16));
      words(el.t4, part(t, 4.3, 4.5), 0);

      put(el.sky1, `translate3d(0, ${(1 - part(t, 0.56, 0.96)) * 101}%, 0)`);
      put(el.sky2, `translate3d(0, ${(1 - part(t, 1.82, 2.2)) * 101}%, 0)`);
      put(el.sky3, `translate3d(0, ${(1 - part(t, 4.04, 4.36)) * 101}%, 0)`);
      const line = t < 1.9 && t > 0.8 ? "light" : "dark";
      if (el.rail.dataset.on !== line) el.rail.dataset.on = line;
      el.rail.style.opacity = String(part(t, 0.9, 1.1));
      el.rail.style.visibility = t < 0.92 ? "hidden" : "visible";
      el.fill.style.transform = `scaleX(${clamp((t - 1) / (LENGTH - 1.1))})`;
      const now = t < 1.95 ? 0 : t < 3.1 ? 1 : t < 4.2 ? 2 : 3;
      stops.forEach((x, n) => { if (n === now) x.setAttribute("aria-current", "step"); else x.removeAttribute("aria-current"); });
    };

    const tick = () => {
      frame = 0;
      const r = film.getBoundingClientRect(), top = parseFloat(getComputedStyle(stage).top) || 0;
      const goal = Math.min(LENGTH, Math.max(0, (top - r.top) / H)), lag = goal - shown;
      // The paper follows the wheel with a little weight, and never falls far behind.
      shown = shown < 0 || Math.abs(lag) < 0.0008 ? goal : shown + lag * 0.16;
      tx += (px - tx) * 0.1; ty += (py - ty) * 0.1;
      draw(shown);
      if (shown !== goal || Math.abs(px - tx) + Math.abs(py - ty) > 0.004) ask();
    };
    const ask = () => { if (!frame) frame = requestAnimationFrame(tick); };
    const seen = () => { const r = film.getBoundingClientRect(); if (r.bottom > -H && r.top < innerHeight) ask(); };
    const move = (e: PointerEvent) => { if (e.pointerType !== "mouse") return; px = e.clientX / W - 0.5; py = e.clientY / H - 0.5; seen(); };
    const size_ = new ResizeObserver(measure);

    const begin = () => { film.dataset.live = ""; measure(); size_.observe(stage); addEventListener("scroll", seen, { passive: true }); addEventListener("pointermove", move, { passive: true }); };
    const end = () => {
      cancelAnimationFrame(frame); frame = 0; size_.disconnect(); removeEventListener("scroll", seen); removeEventListener("pointermove", move);
      delete film.dataset.live; [...Object.values(el), ...rows].forEach((e) => e.removeAttribute("style"));
    };
    const choose = () => { end(); if (!calm.matches) begin(); };
    choose(); calm.addEventListener("change", choose);
    return () => { calm.removeEventListener("change", choose); end(); };
  }, []);

  const jump = (t: number) => {
    const film = root.current!, stage = film.firstElementChild as HTMLElement;
    const top = film.getBoundingClientRect().top + scrollY - (parseFloat(getComputedStyle(stage).top) || 0);
    scrollTo({ top: top + t * stage.clientHeight, behavior: "smooth" });
  };

  return <section className="film" ref={root} aria-label="One job, from proposal to paid">
    <div className="film__stage" data-film="stage">
      <i className="sky sky--1" data-film="sky1" /><i className="sky sky--2" data-film="sky2" /><i className="sky sky--3" data-film="sky3" />

      <div className="shot shot--open">
        <div className="say say--hero" data-film="t0">
          <h1>From proposal to paid, from your own email</h1>
          <p>Send proposals, bookings, invoices and invitations from the address your clients already know.</p>
          <div className="row"><Link className="btn btn--main btn--big" href="/apply">Apply for an account</Link><a className="btn btn--big btn--clear" href="#pricing">See prices</a></div>
        </div>
        <div className="mail" aria-hidden="true">
          <i className="mail__back" data-film="back" /><i className="mail__flap" data-film="flap" />
          <div className="mail__front" data-film="front"><p><strong>Northlight Studio</strong><br />hello@northlight.example</p><p className="mail__to">To: Maya Cole<br />Shop photography</p></div>
        </div>
      </div>

      <div className="shot shot--dark">
        <div className="say" data-film="t1"><h2>They say yes on the page</h2><p>Write a proposal or upload your PDF. Your client opens a private link and accepts, declines or books a call. No login needed.</p></div>
        <article className="paper" data-film="proposal" aria-label="Sample proposal">
          <header><p className="paper__who">Northlight Studio</p><p className="paper__kind">Proposal</p></header>
          <h3>Shop photography for your spring range</h3>
          <p className="paper__soft">One day in your shop, then 14 edited pictures for your website and social pages.</p>
          <dl><div><dt>Photography, one day</dt><dd>₹15,000</dd></div><div><dt>14 edited pictures</dt><dd>₹3,500</dd></div><div><dt>GST 18%</dt><dd>₹3,330</dd></div></dl>
          <p className="paper__sum"><span>Total</span><span>₹21,830</span></p>
          <div className="paper__acts"><span className="act act--on">Accept</span><span className="act">Book a call</span><span className="act">Decline</span></div>
          <p className="stamp" data-film="accepted">Accepted</p>
        </article>
      </div>

      <div className="shot">
        <div className="say" data-film="t2"><h2>They pick a time that suits you both</h2><p>Your booking link shows only your free times. Clients get a calendar invite, and a reminder the day before.</p></div>
        <article className="paper" data-film="booking" aria-label="Sample booking">
          <header><p className="paper__who">Northlight Studio</p><p className="paper__kind">Book a time</p></header>
          <h3>Photography day</h3>
          <p className="paper__soft">January 2027, India time</p>
          <ul className="days">{DAYS.map((d, n) => <li key={d} data-on={n === 1 || undefined}>{d}</li>)}</ul>
          <ul className="times">{TIMES.map((x, n) => <li key={x}>{x}{n === 1 && <b data-film="slot">{x}</b>}</li>)}</ul>
          <p className="remind" data-film="remind"><strong>Booked for Tuesday 12 January, 11:30 am</strong><br />A reminder goes out the day before</p>
        </article>
      </div>

      <div className="shot">
        <div className="say" data-film="t3"><h2>The invoice writes itself</h2><p>An accepted proposal becomes a draft invoice, tax included. Billing many clients? Upload one CSV and check every row before you send.</p></div>
        <article className="paper" data-film="invoice" aria-label="Sample invoice">
          <header><p className="paper__who">Northlight Studio</p><p className="paper__kind">Invoice</p></header>
          <h3>INV-0042</h3>
          <p className="paper__soft">Maya Cole, due 26 January 2027</p>
          <dl><div data-row=""><dt>Photography, one day</dt><dd>₹15,000</dd></div><div data-row=""><dt>14 edited pictures</dt><dd>₹3,500</dd></div><div data-row=""><dt>GST 18%</dt><dd>₹3,330</dd></div></dl>
          <p className="paper__sum" data-row=""><span>Total</span><span>₹21,830</span></p>
          <div className="upi" data-row=""><Code /><p><strong>Pay by UPI</strong><br />Your own code, on every invoice</p></div>
          <p className="stamp" data-film="paid">Paid</p>
        </article>
      </div>

      <div className="shot shot--coral"><div className="say" data-film="t4"><h2>Paid straight to you</h2><p>The money goes from your client to your account. We never hold it. Mark the invoice as paid, and the job is done.</p>
        <div><Link className="btn btn--main btn--big" href="/apply">Apply for an account</Link></div></div></div>

      <div className="rail" data-film="rail"><i><b data-film="fill" /></i>{STOPS.map(([name, t]) => <button key={name} type="button" data-stop="" onClick={() => jump(t)}>{name}</button>)}</div>
    </div>
  </section>;
}

/** Looks like a payment code but holds nothing: it is only a picture. */
function Code() {
  const on = (x: number, y: number) => (x * 7 + y * 13 + x * y * 3) % 5 < 2;
  const eye = (x: number, y: number) => <g key={`${x}${y}`}><path d={`M${x} ${y}h5v5h-5z`} fill="none" stroke="currentColor" /><path d={`M${x + 1.5} ${y + 1.5}h2v2h-2z`} /></g>;
  const dots = []; for (let y = 0; y < 17; y++) for (let x = 0; x < 17; x++) if (!(x < 7 && y < 7) && !(x > 9 && y < 7) && !(x < 7 && y > 9) && on(x, y)) dots.push(`M${x} ${y}h1v1h-1z`);
  return <svg viewBox="0 0 17 17" width="84" height="84" fill="currentColor" aria-hidden="true"><path d={dots.join("")} />{eye(0.5, 0.5)}{eye(11.5, 0.5)}{eye(0.5, 11.5)}</svg>;
}
