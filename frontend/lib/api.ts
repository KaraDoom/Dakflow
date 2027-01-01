"use client";
import { useCallback, useEffect, useRef, useState } from "react";

export class ApiError extends Error {
  constructor(message: string, public status: number, public field?: string) { super(message); }
}

let leaving = false;
/** Sign out and open another page. An answer that arrives late must not open the sign-in page instead. */
export async function leave(path: string, to: string) {
  leaving = true;
  await api("POST", path).catch(() => {});
  location.assign(to);
}

export async function api<T = any>(method: string, path: string, body?: unknown): Promise<T> {
  const isForm = body instanceof FormData;
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method, credentials: "same-origin",
      headers: { "X-Clivoy": "1", ...(body && !isForm ? { "Content-Type": "application/json" } : {}) },
      body: isForm ? body : body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("No connection. Check your internet and try again.", 0);
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && !leaving && !path.includes("/auth/")) {
      const admin = path.startsWith("/admin");
      location.assign(admin ? "/admin/login" : "/login");
    }
    throw new ApiError(data?.message ?? "Something went wrong on our side. Try again in a minute.", response.status, data?.field ?? undefined);
  }
  return data as T;
}

/** Load data and keep the old copy on screen while it reloads. */
export function useApi<T = any>(path: string | null, everyMs?: number) {
  const [state, set] = useState<{ data?: T; error?: string; path?: string | null }>({});
  const latest = useRef(path);
  latest.current = path;
  const reload = useCallback(async () => {
    if (!path) return;
    try {
      const data = await api<T>("GET", path);
      if (latest.current === path) set({ data, path });
    } catch (e) {
      if (latest.current === path) set((s) => ({ data: s.path === path ? s.data : undefined, path, error: (e as Error).message }));
    }
  }, [path]);
  useEffect(() => {
    reload();
    if (!everyMs) return;
    const timer = setInterval(() => { if (!document.hidden) reload(); }, everyMs);
    return () => clearInterval(timer);
  }, [reload, everyMs]);
  return { data: state.path === path ? state.data : undefined, error: state.path === path ? state.error : undefined, reload };
}

/** Run one action at a time, and keep its error. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const running = useRef(false);
  const run = async (work: () => Promise<unknown>) => {
    if (running.current) return false;
    running.current = true;
    setBusy(true);
    setError(null);
    try { await work(); return true; }
    catch (e) { setError(e instanceof ApiError ? e : new ApiError(String(e), 0)); return false; }
    finally { running.current = false; setBusy(false); }
  };
  return { busy, error, run, clear: () => setError(null) };
}

/** A key that stays the same until the action succeeds, so a retry is recognised by the server. */
export function useKey() {
  const [key, setKey] = useState(() => newKey());
  return [key, () => setKey(newKey())] as const;
}
const newKey = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
