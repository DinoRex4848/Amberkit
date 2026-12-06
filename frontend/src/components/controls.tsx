import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown } from "lucide-react";
import { uiZoom } from "../lib/appearance";
import type { Option } from "../lib/types";

export function Eyebrow({ children, small }: { children: ReactNode; small?: boolean }) {
  return <span className={small ? "eyebrow eyebrow-sm" : "eyebrow"}>{children}</span>;
}

export function Tag({ children, kind, title }: { children: ReactNode; kind?: string; title?: string }) {
  const style = kind ? ({ "--tag-color": `var(--${kind})` } as CSSProperties) : undefined;
  return (
    <span className={kind ? "tag tag-colored" : "tag"} style={style} title={title}>
      {children}
    </span>
  );
}

export function Dot({ kind }: { kind: string }) {
  return <span className="dot" style={{ background: `var(--${kind})` }} />;
}

export function Switch({
  on,
  onChange,
  label,
  disabled,
}: {
  on: boolean;
  onChange: (on: boolean) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={label}
      title={label}
      disabled={disabled}
      className={on ? "switch on" : "switch"}
      onClick={(e) => {
        e.stopPropagation();
        onChange(!on);
      }}
    />
  );
}

export function Checkbox({ on, onChange, label, disabled }: { on: boolean; onChange: (on: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button
      type="button"
      role="checkbox"
      aria-checked={on}
      aria-label={label}
      disabled={disabled}
      className={on ? "checkbox on" : "checkbox"}
      onClick={(e) => {
        e.stopPropagation();
        onChange(!on);
      }}
    >
      {on && <Check size={10} strokeWidth={3.5} />}
    </button>
  );
}

export function Slider({
  value,
  min,
  max,
  step = 1,
  onChange,
  label,
  display,
  title,
}: {
  value: number;
  min: number;
  max: number;
  step?: number;
  onChange: (v: number) => void;
  label: string;
  /** Text shown for the value, when the number itself is not meaningful. */
  display?: string;
  title?: string;
}) {
  const pct = ((value - min) / (max - min || 1)) * 100;
  return (
    <div className="slider-field" title={title}>
      <div className="field-row">
        <span>{label}</span>
        <span className="num">{display ?? value}</span>
      </div>
      <input
        type="range"
        className="slider"
        aria-label={label}
        min={min}
        max={max}
        step={step}
        value={value}
        style={{ "--fill": `${pct}%` } as CSSProperties}
        onChange={(e) => onChange(Number(e.target.value))}
      />
    </div>
  );
}

export function Segmented<T extends string>({
  value,
  options,
  onChange,
}: {
  value: T;
  options: { value: T; label: string; icon?: ReactNode; title?: string }[];
  onChange: (v: T) => void;
}) {
  return (
    <div className="segmented" role="radiogroup">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          aria-label={o.title}
          title={o.title}
          className={value === o.value ? "on" : ""}
          onClick={() => onChange(o.value)}
        >
          {o.icon}
          {o.label}
        </button>
      ))}
    </div>
  );
}

/**
 * A custom drop-down. Native selects look different on Windows and Linux,
 * so this draws its own list, positioned over everything in a portal.
 */
export function Select({
  value,
  options,
  onChange,
  label,
  wide,
}: {
  value: string;
  options: Option[];
  onChange: (v: string) => void;
  label: string;
  wide?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [pos, setPos] = useState<{ left: number; top: number; width: number; up: boolean }>();
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const current = options.find((o) => o.value === value);

  // Position and highlight are set once, when the list opens. Depending on
  // `options` here made the highlight jump back every time a parent re-rendered
  // (progress updates arrive every second), which looked like flicker.
  const latest = useRef({ options, value });
  latest.current = { options, value };
  useLayoutEffect(() => {
    if (!open || !button.current) return;
    const { options: opts, value: v } = latest.current;
    const z = uiZoom();
    const r = button.current.getBoundingClientRect();
    const below = window.innerHeight - r.bottom;
    const up = below < Math.min(260, opts.length * 30 + 12) && r.top > below;
    setPos({ left: r.left / z, top: (up ? r.top : r.bottom) / z, width: r.width / z, up });
    // Opened by typing: the option typed for, else the chosen one.
    setActive(typedTo.current ?? Math.max(0, opts.findIndex((o) => o.value === v)));
    typedTo.current = null;
  }, [open]);

  // The highlighted option stays in sight in a long list, whether reached by typing or the arrow keys.
  useEffect(() => {
    if (!open || !pos) return;
    const el = list.current?.children[active] as HTMLElement | undefined;
    el?.scrollIntoView({ block: "nearest" });
  }, [open, pos, active]);

  // Typing jumps to an option, as in a native list: "ger" to German, "jpn" to the option whose value is jpn.
  // Letters typed within a moment of each other add up; the same letter again goes to the next match.
  const typed = useRef({ text: "", at: 0 });
  const typedTo = useRef<number | null>(null);
  const find = (key: string, from: number): number | null => {
    const now = Date.now();
    const text = (now - typed.current.at < 800 ? typed.current.text : "") + key.toLowerCase();
    typed.current = { text, at: now };
    const repeat = text.length > 1 && [...text].every((ch) => ch === text[0]);
    const want = repeat ? text[0] : text;
    const label = (o: Option) => o.label.toLowerCase();
    const tests = [
      (o: Option) => label(o).startsWith(want),
      (o: Option) => o.value.toLowerCase().startsWith(want),
      (o: Option) => label(o).split(/[\s(]+/).some((w) => w.startsWith(want)),
    ];
    for (const test of tests) {
      const hits = options.map((o, i) => (test(o) ? i : -1)).filter((i) => i >= 0);
      if (!hits.length) continue;
      // A fresh search starts from the top; the same letter again moves to the match after the current one.
      return repeat || want.length === 1 ? (hits.find((i) => i > from) ?? hits[0]) : hits[0];
    }
    return null;
  };
  const printable = (e: React.KeyboardEvent) => e.key.length === 1 && e.key !== " " && !e.ctrlKey && !e.metaKey && !e.altKey;

  useEffect(() => {
    if (!open) return;
    const close = (e: Event) => {
      if (e.target instanceof Node && (list.current?.contains(e.target) || button.current?.contains(e.target))) return;
      setOpen(false);
    };
    const closeNow = () => setOpen(false);
    document.addEventListener("mousedown", close);
    window.addEventListener("resize", closeNow);
    document.addEventListener("scroll", close, true);
    return () => {
      document.removeEventListener("mousedown", close);
      window.removeEventListener("resize", closeNow);
      document.removeEventListener("scroll", close, true);
    };
  }, [open]);

  const choose = (v: string) => {
    onChange(v);
    setOpen(false);
    button.current?.focus();
  };

  const onKey = (e: React.KeyboardEvent) => {
    if (!open) {
      if (["ArrowDown", "ArrowUp", "Enter", " "].includes(e.key)) {
        e.preventDefault();
        setOpen(true);
      } else if (printable(e)) {
        e.preventDefault();
        typedTo.current = find(e.key, Math.max(0, options.findIndex((o) => o.value === value)));
        setOpen(true);
      }
      return;
    }
    if (printable(e)) {
      e.preventDefault();
      const hit = find(e.key, active);
      if (hit !== null) setActive(hit);
      return;
    }
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((a) => Math.min(options.length - 1, a + 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => Math.max(0, a - 1));
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      if (options[active]) choose(options[active].value);
    } else if (e.key === "Tab") {
      setOpen(false);
    }
  };

  return (
    <>
      <button
        ref={button}
        type="button"
        className={wide ? "select wide" : "select"}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={label}
        onClick={() => setOpen((o) => !o)}
        onKeyDown={onKey}
      >
        <span className="select-value">{current?.label ?? value}</span>
        <ChevronDown size={14} className="select-chevron" />
      </button>
      {open &&
        pos &&
        createPortal(
          <div
            ref={list}
            className={pos.up ? "select-list up" : "select-list"}
            role="listbox"
            aria-label={label}
            style={{
              left: pos.left,
              top: pos.up ? undefined : pos.top + 4,
              bottom: pos.up ? window.innerHeight / uiZoom() - pos.top + 4 : undefined,
              minWidth: pos.width,
            }}
          >
            {options.map((o, i) => (
              <div
                key={o.value}
                role="option"
                aria-selected={o.value === value}
                className={`select-option${i === active ? " active" : ""}${o.value === value ? " chosen" : ""}`}
                onPointerMove={() => i !== active && setActive(i)}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => choose(o.value)}
              >
                <span>{o.label}</span>
                {o.value === value && <Check size={13} />}
              </div>
            ))}
          </div>,
          document.body,
        )}
    </>
  );
}

export function Kbd({ keys }: { keys: string }) {
  return (
    <span className="kbd-group">
      {keys.split("+").map((k, i) => (
        <kbd key={i}>{k}</kbd>
      ))}
    </span>
  );
}

export function Logo() {
  return (
    <div className="brand" aria-label="Amberkit">
      <span className="mark" aria-hidden="true">
        a.
      </span>
      <span className="brand-name">
        AMBER
        <small>KIT</small>
      </span>
    </div>
  );
}
