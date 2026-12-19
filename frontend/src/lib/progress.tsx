import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { connectEvents } from "./api";
import type { ExportStats, LogLine, QueueItem } from "./types";

/** Live progress by queue job id (percent and a line such as "13.4 fps · 12 min left") and by source id. */
export interface Progress {
  jobs: Record<string, { progress: number; detail: string; performance?: ExportStats | null }>;
  sources: Record<string, number>;
  /** Background indexing by source id: 0–99 while it runs, 100 when ready, -1 when it could not be done. */
  index: Record<string, number>;
}

const EMPTY: Progress = { jobs: {}, sources: {}, index: {} };
const ProgressContext = createContext<Progress>(EMPTY);

/**
 * Owns the event connection to the core.
 *
 * Progress ticks often, so it lives here rather than in the project: only the
 * components that show a percentage (useProgress) re-render on a tick, not the
 * whole window. `children` comes from the parent, so React leaves it alone
 * when only this provider's state changes. Queue and log changes are rarer and
 * go to the app through callbacks.
 */
export function ProgressProvider({
  enabled,
  onConnection,
  onQueue,
  onLog,
  onWhenDone,
  children,
}: {
  enabled: boolean;
  onConnection: (open: boolean) => void;
  onQueue: (queue: QueueItem[], paused: boolean) => void;
  onLog: (line: LogLine) => void;
  onWhenDone: (action: string, at: number) => void;
  children: ReactNode;
}) {
  const [progress, setProgress] = useState<Progress>(EMPTY);
  // Latest callbacks, so the connection is not reopened when they change.
  const handlers = useRef({ onConnection, onQueue, onLog, onWhenDone });
  handlers.current = { onConnection, onQueue, onLog, onWhenDone };

  useEffect(() => {
    if (!enabled) return;
    return connectEvents(
      (e) => {
        if (e.type === "progress") {
          setProgress((p) => ({
            ...p,
            jobs: { ...p.jobs, [e.job]: { progress: e.progress, detail: e.detail, performance: e.performance } },
            sources: e.source ? { ...p.sources, [e.source]: e.progress } : p.sources,
          }));
        } else if (e.type === "index") {
          setProgress((p) => ({ ...p, index: { ...p.index, [e.source]: e.percent } }));
        } else if (e.type === "queue") {
          // The completed report is available on demand. Discard its live graph here.
          const running = e.queue.find((q) => q.state === "running");
          setProgress((p) => ({ ...p, jobs: running && p.jobs[running.id] ? { [running.id]: p.jobs[running.id] } : {} }));
          handlers.current.onQueue(e.queue, Boolean(e.paused));
        } else if (e.type === "log") {
          handlers.current.onLog(e.line);
        } else if (e.type === "when_done") {
          handlers.current.onWhenDone(e.action, e.at);
        }
      },
      (open) => handlers.current.onConnection(open),
    );
  }, [enabled]);

  return <ProgressContext.Provider value={progress}>{children}</ProgressContext.Provider>;
}

export const useProgress = () => useContext(ProgressContext);
