import { useEffect, useRef, type ReactNode } from "react";
import { X } from "lucide-react";

/** A small modal dialog over the window. Esc or the close button dismisses it. */
export function Dialog({
  title,
  icon,
  children,
  actions,
  onClose,
  wide,
}: {
  title: string;
  icon?: ReactNode;
  children: ReactNode;
  actions: ReactNode;
  onClose: () => void;
  /** For long content, such as a command or a script. */
  wide?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    // Keep the focus an input requested, such as the name when creating a Library group.
    if (!ref.current?.contains(previous)) ref.current?.querySelector<HTMLElement>(".btn.primary, .btn")?.focus();
    return () => previous?.focus?.();
  }, []);

  return (
    <div
      className="overlay"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={ref}
        className={wide ? "dialog small-dialog wide-dialog" : "dialog small-dialog"}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.stopPropagation();
            onClose();
          }
        }}
      >
        <div className="small-dialog-head">
          {icon}
          <h2>{title}</h2>
          <span className="grow" />
          <button className="icon-btn" onClick={onClose} aria-label="Close" title="Close (Esc)">
            <X size={16} />
          </button>
        </div>
        <div className="small-dialog-body">{children}</div>
        <div className="small-dialog-actions">{actions}</div>
      </div>
    </div>
  );
}
