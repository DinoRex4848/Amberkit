import { Check } from "lucide-react";
import type { CSSProperties } from "react";
import type { Theme } from "../lib/types";

const SWATCH: string[] = ["bg", "panel", "raised", "text", "accent", "ok", "warn", "kind-video", "kind-encode", "kind-tracks"];

/** A theme drawn in its own colours, so it can be judged before it is picked. */
export function ThemeCard({ theme, active, onPick }: { theme: Theme; active: boolean; onPick: () => void }) {
  const t = theme.tokens;
  const own = {
    "--c-bg": t.bg,
    "--c-panel": t.panel,
    "--c-line": t.line,
    "--c-text": t.text,
    "--c-muted": t.muted,
    "--c-accent": t.accent,
    "--c-on-accent": t["on-accent"],
  } as CSSProperties;
  return (
    <button type="button" className={active ? "theme-card on" : "theme-card"} onClick={onPick} aria-pressed={active}>
      <div className="theme-preview" style={own}>
        <div className="tp-bar">
          <span className="tp-mark">a.</span>
          <span className="tp-tab">Work</span>
          <span className="tp-btn">Start</span>
        </div>
        <div className="tp-swatches">
          {SWATCH.map((k) => (
            <i key={k} style={{ background: t[k] }} title={k} />
          ))}
        </div>
      </div>
      <div className="theme-meta">
        <span className="theme-name">
          {theme.name}
          {!theme.builtin && <span className="muted"> · yours</span>}
        </span>
        {active && <Check size={14} className="accent-text" />}
      </div>
      {theme.description && <span className="theme-desc">{theme.description}</span>}
    </button>
  );
}
