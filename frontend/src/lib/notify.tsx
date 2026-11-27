import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import { CircleAlert, CircleCheck, Info, Unplug, X } from "lucide-react";

export type ToastKind = "info" | "ok" | "warn" | "danger" | "unwired";

interface Toast {
  id: number;
  key: string;
  kind: ToastKind;
  title: string;
  text?: string;
  action?: ToastAction;
}

export interface ToastAction {
  label: string;
  run: () => void;
}

interface Notify {
  push: (kind: ToastKind, title: string, text?: string, action?: ToastAction) => void;
  /** Rule from the milestone plan: a control that is not connected yet says so. */
  notWired: (what: string, when?: string) => void;
}

const NotifyContext = createContext<Notify | null>(null);

const ICONS = { info: Info, ok: CircleCheck, warn: CircleAlert, danger: CircleAlert, unwired: Unplug };

export function NotifyProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const next = useRef(1);

  const dismiss = useCallback((id: number) => setToasts((all) => all.filter((t) => t.id !== id)), []);

  const push = useCallback(
    (kind: ToastKind, title: string, text?: string, action?: ToastAction) => {
      const id = next.current++;
      const key = `${kind}\n${title}\n${text ?? ""}`;
      // The same message replaces itself instead of stacking up.
      setToasts((all) => [...all.filter((t) => t.key !== key), { id, key, kind, title, text, action }].slice(-4));
      window.setTimeout(() => dismiss(id), kind === "danger" || action ? 9000 : 4500);
    },
    [dismiss],
  );

  const notWired = useCallback(
    (what: string, when?: string) => push("unwired", `Not wired yet: ${what}`, when ? `Arrives in ${when}.` : undefined),
    [push],
  );

  const value = useMemo(() => ({ push, notWired }), [push, notWired]);

  return (
    <NotifyContext.Provider value={value}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => {
          const Icon = ICONS[t.kind];
          return (
            <div key={t.id} className={`toast msg msg-${t.kind}`}>
              <Icon size={15} className="toast-icon" />
              <div className="toast-body">
                <div className="toast-title">{t.title}</div>
                {t.text && <div className="toast-text">{t.text}</div>}
                {t.action && (
                  <button
                    className="btn small toast-action"
                    onClick={() => {
                      t.action!.run();
                      dismiss(t.id);
                    }}
                  >
                    {t.action.label}
                  </button>
                )}
              </div>
              <button className="icon-btn" aria-label="Dismiss" onClick={() => dismiss(t.id)}>
                <X size={13} />
              </button>
            </div>
          );
        })}
      </div>
    </NotifyContext.Provider>
  );
}

export function useNotify(): Notify {
  const ctx = useContext(NotifyContext);
  if (!ctx) throw new Error("useNotify outside NotifyProvider");
  return ctx;
}
