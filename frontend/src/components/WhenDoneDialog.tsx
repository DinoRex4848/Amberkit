import { useEffect, useState } from "react";
import { Moon, Power } from "lucide-react";
import { Dialog } from "./Dialog";

const WHAT: Record<string, { title: string; verb: string }> = {
  sleep: { title: "Going to sleep", verb: "puts the computer to sleep" },
  shutdown: { title: "Shutting down", verb: "shuts the computer down" },
};

/**
 * The countdown before sleeping or shutting down when the queue finishes (Settings > General > When the queue
 * finishes). Cancel is the main button, so Enter or Esc stops it: anyone still at the computer can.
 */
export function WhenDoneDialog({ action, at, onCancel }: { action: string; at: number; onCancel: () => void }) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now() / 1000), 250);
    return () => window.clearInterval(timer);
  }, []);
  const what = WHAT[action] ?? WHAT.sleep;
  const left = Math.max(0, Math.ceil(at - now));
  return (
    <Dialog
      title={what.title}
      icon={action === "shutdown" ? <Power size={17} className="warn-text" /> : <Moon size={17} className="warn-text" />}
      onClose={onCancel}
      actions={
        <button className="btn primary" onClick={onCancel}>
          Cancel
        </button>
      }
    >
      <p>
        The queue has finished. In <strong>{left} s</strong> Amberkit {what.verb}, as Settings &gt; General &gt; When
        the queue finishes asks.
      </p>
    </Dialog>
  );
}
