import { useSyncExternalStore } from "react";
import { CheckCircle, WarningCircle } from "@phosphor-icons/react";

type T = { id: number; kind: "ok" | "error"; text: string };
let items: T[] = [];
let seq = 0;
const subs = new Set<() => void>();
const emit = () => subs.forEach((s) => s());

export function toast(text: string, kind: "ok" | "error" = "ok") {
  const id = ++seq;
  items = [...items, { id, kind, text }];
  emit();
  setTimeout(() => {
    items = items.filter((t) => t.id !== id);
    emit();
  }, kind === "error" ? 6000 : 3200);
}

export const toastError = (e: unknown) => toast(e instanceof Error ? e.message : String(e), "error");

export function Toasts() {
  const list = useSyncExternalStore((cb) => { subs.add(cb); return () => subs.delete(cb); }, () => items);
  return (
    <div className="toasts" role="status" aria-live="polite">
      {list.map((t) => (
        <div key={t.id} className={`toast ${t.kind}`}>
          {t.kind === "ok" ? <CheckCircle size={16} weight="fill" /> : <WarningCircle size={16} weight="fill" />}
          <span>{t.text}</span>
        </div>
      ))}
    </div>
  );
}
