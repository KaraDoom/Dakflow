"use client";
import { useEffect, useRef } from "react";

const SRC = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
let loading: Promise<void> | undefined;
const load = () => loading ??= new Promise<void>((done, fail) => {
  const s = document.createElement("script");
  s.src = SRC; s.async = true; s.onload = () => done(); s.onerror = () => { loading = undefined; fail(); };
  document.head.append(s);
});

/** Cloudflare Turnstile. Change `round` to ask again, because each answer works only once. */
export function Captcha({ siteKey, round, onAnswer, onFail }: { siteKey: string; round: number; onAnswer: (token: string) => void; onFail: () => void }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let id: string | undefined, gone = false;
    onAnswer("");
    load().then(() => {
      const turnstile = (window as any).turnstile;
      if (!gone && box.current) id = turnstile.render(box.current, { sitekey: siteKey, callback: onAnswer, "expired-callback": () => onAnswer(""), "error-callback": onFail });
    }, onFail);
    return () => { gone = true; if (id) (window as any).turnstile.remove(id); };
  }, [siteKey, round]);
  return <div ref={box} style={{ minHeight: 65 }} />;
}
