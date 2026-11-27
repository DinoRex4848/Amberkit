import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { connectEvents } from "./api";

/** Live progress (percent) by queue job id and by source id. */
export interface Progress {
  jobs: Record<string, number>;
  sources: Record<string, number>;
}

const EMPTY: Progress = { jobs: {}, sources: {} };
const ProgressContext = createContext<Progress>(EMPTY);

/**
 * Owns the event connection to the core and the live progress it reports.
 *
 * Progress ticks often, so it lives here rather than in the project: only the
 * components that show a percentage (useProgress) re-render on a tick, not the
 * whole window. `children` comes from the parent, so React leaves it alone
 * when only this provider's state changes.
 */
export function ProgressProvider({
  enabled,
  onConnection,
  children,
}: {
  enabled: boolean;
  onConnection: (open: boolean) => void;
  children: ReactNode;
}) {
  const [progress, setProgress] = useState<Progress>(EMPTY);

  useEffect(() => {
    if (!enabled) return;
    return connectEvents((e) => {
      if (e.type !== "progress") return;
      setProgress((p) => ({
        jobs: { ...p.jobs, [e.job]: e.progress },
        sources: { ...p.sources, [e.source]: e.progress },
      }));
    }, onConnection);
  }, [enabled, onConnection]);

  return <ProgressContext.Provider value={progress}>{children}</ProgressContext.Provider>;
}

export const useProgress = () => useContext(ProgressContext);
