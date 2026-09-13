import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Button } from "./ui";
import { toast, toastError } from "./toast";

/** Pause or wake every bot at once. Separate from the kill switch: it stops the watching itself (price polling,
 *  scanners, news scoring with Claude), so the engine uses no API tokens while paused. */
export function StandbyDialog({ open, onClose, standby, openPositions }: { open: boolean; onClose: () => void; standby: boolean; openPositions: number }) {
  const ref = useRef<HTMLDialogElement>(null);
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
      await api.post("/standby", { on: !standby });
      toast(standby ? "Bots are watching again" : "All bots paused. No tokens are used.");
      qc.invalidateQueries();
      onClose();
    } catch (e) {
      toastError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <dialog ref={ref} className="dialog" onClose={onClose} aria-labelledby="standby-title">
      <div className="dialog-body">
        <h2 id="standby-title">{standby ? "Wake all bots?" : "Pause all bots?"}</h2>
        {standby ? (
          <p>Every bot starts watching the market again: prices, scanners, forecasts and news scoring with Claude, which uses API tokens. Bots you paused one by one stay paused, and the kill switch keeps its setting.</p>
        ) : (
          <>
            <p>Every bot stops watching: no price updates, no scanners or forecasts, and no news scoring with Claude, so no API tokens are used. It stays paused after a restart until you wake it.</p>
            {openPositions > 0 ? (
              <p className="warn-note"><b>{openPositions} open position{openPositions === 1 ? " is" : "s are"} not monitored while paused.</b> Stops and exits only run while the bots watch prices. Close them first with the kill switch if that matters.</p>
            ) : (
              <p className="faint">No positions are open, so nothing is left unwatched.</p>
            )}
          </>
        )}
      </div>
      <div className="dialog-actions">
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="primary" loading={busy} onClick={run}>{standby ? "Wake bots" : "Pause all bots"}</Button>
      </div>
    </dialog>
  );
}
