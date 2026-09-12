import { useSyncExternalStore } from "react";

// Hash router: #/bots/rsi2_reversion?tab=settings. No dependency, survives reloads, works behind any static host.
export interface Route { path: string[]; query: URLSearchParams; raw: string }

function read(): Route {
  const raw = location.hash.replace(/^#/, "") || "/";
  const [p, q = ""] = raw.split("?");
  return { path: p.split("/").filter(Boolean), query: new URLSearchParams(q), raw };
}

let current = read();
const subs = new Set<() => void>();
window.addEventListener("hashchange", () => {
  current = read();
  subs.forEach((s) => s());
});

export function useRoute(): Route {
  return useSyncExternalStore(
    (cb) => {
      subs.add(cb);
      return () => subs.delete(cb);
    },
    () => current,
  );
}

export function href(path: string, query?: Record<string, string | undefined>): string {
  const q = query ? new URLSearchParams(Object.entries(query).filter(([, v]) => v !== undefined) as [string, string][]).toString() : "";
  return `#${path}${q ? `?${q}` : ""}`;
}

export function navigate(path: string, query?: Record<string, string | undefined>, replace = false) {
  const h = href(path, query);
  if (replace) history.replaceState(null, "", h);
  else location.hash = h;
  if (replace) {
    current = read();
    subs.forEach((s) => s());
  }
}

/** Update one query param on the current route without adding a history entry. */
export function setQuery(key: string, value: string | undefined) {
  const r = read();
  const q = new URLSearchParams(r.query);
  if (value === undefined) q.delete(key);
  else q.set(key, value);
  const s = q.toString();
  history.replaceState(null, "", `#/${r.path.join("/")}${s ? `?${s}` : ""}`);
  current = read();
  subs.forEach((cb) => cb());
}
