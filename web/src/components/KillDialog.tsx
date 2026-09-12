import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Button } from "./ui";
import { toast, toastError } from "./toast";

/** Kill switch confirmation. A real dialog is justified here: it is destructive and needs protected focus. */
export function KillDialog({ open, onClose, halted }: { open: boolean; onClose: () => void; halted: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [flatten, setFlatten] = useState(true);
  const [busy, setBusy] = useState(false);
  const qc = useQueryClient();
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);

  const run = async () => {
    setBusy(true);
    try {
      if (halted) {
        await api.post("/resume");
        toast("Trading resumed");
      } else {
        await api.post(`/kill?flatten=${flatten}`);
        toast(flatten ? "Halted. Closing all positions." : "Halted. Positions kept.");
      }
      qc.invalidateQueries();
      onClose();
    } catch (e) {
      toastError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <dialog ref={ref} className="dialog" onClose={onClose} aria-labelledby="kill-title">
      <div className="dialog-body">
        <h2 id="kill-title">{halted ? "Resume trading?" : "Stop all trading?"}</h2>
        {halted ? (
          <p>Bots may open new trades again, within the risk limits. Bots you disabled stay disabled.</p>
        ) : (
          <>
            <p>Every bot stops opening trades immediately. The halt stays on after a restart until you resume.</p>
            <label className="choice">
              <input type="radio" name="kill" checked={flatten} onChange={() => setFlatten(true)} />
              <b>Halt and close all positions</b>
              <small>Sells everything at market now.</small>
            </label>
            <label className="choice">
              <input type="radio" name="kill" checked={!flatten} onChange={() => setFlatten(false)} />
              <b>Halt, keep positions</b>
              <small>Open trades keep their stops and exits.</small>
            </label>
          </>
        )}
      </div>
      <div className="dialog-actions">
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        {halted ? (
          <Button variant="primary" loading={busy} onClick={run}>Resume trading</Button>
        ) : (
          <Button variant="danger" className="solid" loading={busy} onClick={run}>{flatten ? "Halt and close all" : "Halt trading"}</Button>
        )}
      </div>
    </dialog>
  );
}
