import { useEffect, useState, useSyncExternalStore } from "react";
import type { StatusPayload } from "./types";

// One WebSocket for the whole app. The server pushes the /api/status payload every 3 s.
type Listener = () => void;
let latest: StatusPayload | null = null;
let connected = false;
const listeners = new Set<Listener>();
let started = false;

function emit() {
  listeners.forEach((l) => l());
}

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.onopen = () => {
    connected = true;
    emit();
  };
  ws.onmessage = (ev) => {
    try {
      latest = JSON.parse(ev.data);
      emit();
    } catch {
      /* ignore malformed frame */
    }
  };
  ws.onclose = () => {
    connected = false;
    emit();
    setTimeout(connect, 2000);
  };
  ws.onerror = () => ws.close();
}

async function prime() {
  try {
    const r = await fetch("/api/status");
    if (r.ok && !latest) {
      latest = await r.json();
      emit();
    }
  } catch {
    /* ws will retry */
  }
}

function subscribe(l: Listener) {
  if (!started) {
    started = true;
    prime();
    connect();
  }
  listeners.add(l);
  return () => listeners.delete(l);
}

/** Latest platform status (null until the first frame). Re-renders on every push. */
export function useLive(): StatusPayload | null {
  return useSyncExternalStore(subscribe, () => latest);
}

export function useConnected(): boolean {
  return useSyncExternalStore(subscribe, () => connected);
}

/** Forces a re-render every `ms` so relative times ("12 s ago") stay fresh. */
export function useTick(ms = 1000): number {
  const [n, setN] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setN((x) => x + 1), ms);
    return () => clearInterval(id);
  }, [ms]);
  return n;
}
