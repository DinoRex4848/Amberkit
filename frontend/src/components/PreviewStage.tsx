import { memo, useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { ChevronLeft, ChevronRight, Columns2, Image, ImageUpscale, Minus, Plus, SquareSplitHorizontal } from "lucide-react";
import { useNotify } from "../lib/notify";
import { trackPointer } from "../lib/pointer";
import type { Project } from "../lib/types";
import { Eyebrow, Segmented, Select } from "./controls";

export type CompareMode = "split" | "side" | "source" | "result";

/** Zoom steps for the buttons and menu, as a percentage of the source's real pixels. */
const STEPS = [100, 200, 400, 800];
const MAX_PERCENT = 800;
/** Holding still this long on the picture shows the other image (A/B). */
const HOLD_DELAY = 140;

/**
 * Zoom and pan, shared by every compare mode so the views stay in step, and so
 * Side by side shows both frames at the same place and zoom.
 *
 * The viewing area is the whole panel (each half, in Side by side), not a box
 * the shape of the video: zooming in grows the frame until it fills the panel,
 * so tall panels end up showing tall crops.
 *
 * `pct` is the zoom as a percentage of the source's real pixels (100 = one source
 * pixel per screen pixel), or "out" for as far out as allowed: whichever is
 * smaller of 100% and the zoom at which the whole frame fits.
 * `u` and `v` say which point of the frame sits in the middle of the viewing
 * area, as fractions of the frame from its centre (0, 0 = the middle).
 */
interface View {
  pct: number | "out";
  u: number;
  v: number;
}

const HOME: View = { pct: "out", u: 0, v: 0 };

interface Geometry {
  /** Viewing area in screen pixels. */
  vw: number;
  vh: number;
  /** Zoom at which the whole frame just fits the viewing area. */
  fit: number;
  /** Farthest out: 100% or fit, whichever is smaller. */
  min: number;
}

function effective(v: View, g: Geometry): number {
  return v.pct === "out" ? g.min : Math.max(g.min, Math.min(MAX_PERCENT, v.pct));
}

/** Keep the pan inside the frame: a frame bigger than the view always covers it. */
function clampPan(v: View, g: Geometry, srcW: number, srcH: number): View {
  const pct = effective(v, g);
  const fw = (srcW * pct) / 100;
  const fh = (srcH * pct) / 100;
  const lu = fw > g.vw ? (fw - g.vw) / (2 * fw) : 0;
  const lv = fh > g.vh ? (fh - g.vh) / (2 * fh) : 0;
  return { pct: v.pct, u: Math.max(-lu, Math.min(lu, v.u)), v: Math.max(-lv, Math.min(lv, v.v)) };
}

/**
 * The next zoom from `from` towards `to`, never jumping over Fit or 100%:
 * a scroll that would cross one of them stops there first.
 */
function snap(from: number, to: number, g: Geometry): number {
  const stops = [g.fit, 100].filter((st) => st >= g.min - 0.01 && st <= MAX_PERCENT);
  const eps = 0.25;
  if (to > from) {
    const hit = stops.filter((st) => st > from + eps && st < to - eps).sort((a, b) => a - b)[0];
    return hit ?? to;
  }
  const hit = stops.filter((st) => st < from - eps && st > to + eps).sort((a, b) => b - a)[0];
  return hit ?? to;
}

/**
 * The frame preview. In milestone 0 the "frame" is a drawn placeholder;
 * real frames arrive with the preview in milestone 3.
 */
const dims = ([w, h]: [number, number]) => `${w}×${h}`;

/** Memoised: progress ticks and edits elsewhere do not re-render the preview. */
export const PreviewStage = memo(function PreviewStage({
  preview,
  sourceName,
  mode,
  onMode,
}: {
  preview: Project["preview"];
  sourceName: string;
  mode: CompareMode;
  onMode: (m: CompareMode) => void;
}) {
  const { notWired } = useNotify();
  const p = preview;
  const [split, setSplit] = useState(50);
  const [held, setHeld] = useState(false);
  const [view, setView] = useState<View>(HOME);
  const [panning, setPanning] = useState(false);
  const [stageSize, setStageSize] = useState({ w: 0, h: 0 }); // screen pixels
  const stage = useRef<HTMLDivElement>(null);

  // A/B: in Source or Result view, click and hold to see the other one.
  const holdable = mode === "source" || mode === "result";
  const shown = holdable && held ? (mode === "source" ? "result" : "source") : mode;

  const [srcW, srcH] = p.source_size;

  useEffect(() => {
    const el = stage.current;
    if (!el) return;
    // getBoundingClientRect is in on-screen CSS pixels (after the interface size);
    // devicePixelRatio turns those into real screen pixels.
    const measure = () => {
      const r = el.getBoundingClientRect();
      setStageSize({ w: r.width * window.devicePixelRatio, h: r.height * window.devicePixelRatio });
    };
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const measured = stageSize.w > 0 && stageSize.h > 0;
  const vw = Math.max(1, mode === "side" ? stageSize.w / 2 : stageSize.w);
  const vh = Math.max(1, stageSize.h);
  const fit = Math.min(vw / srcW, vh / srcH) * 100;
  const g: Geometry = { vw, vh, fit, min: measured ? Math.min(100, fit) : 100 };
  const shownView = clampPan(view, g, srcW, srcH);
  const percent = effective(shownView, g);
  const atMin = percent <= g.min + 0.25;
  // Frame size as a fraction of the viewing area (CSS percentages, so no unit maths).
  const wf = measured ? (srcW * percent) / 100 / vw : 1;
  const hf = measured ? (srcH * percent) / 100 / vh : 1;
  const canPanAtAll = measured && (wf > 1.0001 || hf > 1.0001);

  // Zoom to `target`, keeping the point at (dx, dy) screen pixels from the
  // viewing area's centre where it is.
  const zoomTo = (target: number, dx = 0, dy = 0) =>
    setView((cur) => {
        const from = clampPan(cur, g, srcW, srcH);
        const p1 = effective(from, g);
        const p2 = Math.max(g.min, Math.min(MAX_PERCENT, target));
        const fw1 = (srcW * p1) / 100, fh1 = (srcH * p1) / 100;
        const fw2 = (srcW * p2) / 100, fh2 = (srcH * p2) / 100;
        const next: View = {
          pct: p2 <= g.min + 0.01 ? "out" : p2,
          u: from.u + dx / fw1 - dx / fw2,
          v: from.v + dy / fh1 - dy / fh2,
        };
        return clampPan(next, g, srcW, srcH);
      });

  /** Zoom stops for the buttons and menu: Fit plus the fixed steps, inside the range. */
  const stops = [...new Set([g.fit, ...STEPS].map((st) => Math.round(st * 100) / 100))]
    .filter((st) => st >= g.min - 0.01 && st <= MAX_PERCENT)
    .sort((a, b) => a - b);
  const zoomIn = () => {
    const next = stops.find((st) => st > percent + 0.5);
    if (next !== undefined) zoomTo(next);
  };
  const zoomOut = () => {
    const prev = [...stops].reverse().find((st) => st < percent - 0.5);
    zoomTo(prev ?? g.min);
  };

  // Keyboard shortcuts arrive from the app as events (see App.tsx). The listener
  // is added once and calls the latest handler through a ref, like the wheel below.
  const shortcutRef = useRef<(id: string) => void>(() => undefined);
  shortcutRef.current = (id) => {
    if (id === "zoom_in") zoomIn();
    else if (id === "zoom_out") zoomOut();
    else if (id === "zoom_reset") zoomTo(100);
  };
  useEffect(() => {
    const on = (e: Event) => shortcutRef.current((e as CustomEvent<string>).detail);
    window.addEventListener("amberkit:shortcut", on);
    return () => window.removeEventListener("amberkit:shortcut", on);
  }, []);

  /** The viewing area under the pointer, and the pointer's offset from its centre in screen pixels. */
  const viewportAt = (clientX: number, clientY: number) => {
    const vps = [...(stage.current?.querySelectorAll<HTMLElement>(".vp") ?? [])];
    const el = vps.find((b) => {
      const r = b.getBoundingClientRect();
      return clientX >= r.left && clientX <= r.right;
    }) ?? vps[0];
    const r = el?.getBoundingClientRect();
    if (!r) return null;
    const dpr = window.devicePixelRatio;
    return { r, dx: (clientX - (r.left + r.width / 2)) * dpr, dy: (clientY - (r.top + r.height / 2)) * dpr };
  };

  // Mouse wheel zooms around the pointer, stopping at Fit and 100% on the way.
  // Needs a non-passive listener so the page does not scroll.
  const wheelRef = useRef<(e: WheelEvent) => void>(() => undefined);
  wheelRef.current = (e: WheelEvent) => {
    e.preventDefault();
    const at = viewportAt(e.clientX, e.clientY);
    if (!at || !measured) return;
    const factor = Math.pow(1.2, -Math.sign(e.deltaY) * Math.min(3, Math.abs(e.deltaY) / 100 || 1));
    zoomTo(snap(percent, percent * factor, g), at.dx, at.dy);
  };
  useEffect(() => {
    const el = stage.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => wheelRef.current(e);
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);

  // Press on the picture: drag to move around when the frame is bigger than the
  // view; in Source or Result, hold still to see the other image. Middle button always moves.
  const onPointerDown = (e: React.PointerEvent) => {
    if (e.button !== 0 && e.button !== 1) return;
    if (e.button === 1) e.preventDefault();
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      /* capture is a nicety */
    }
    const start = { x: e.clientX, y: e.clientY, view: shownView };
    const canPan = canPanAtAll;
    const fw = (srcW * percent) / 100;
    const fh = (srcH * percent) / 100;
    const dpr = window.devicePixelRatio;
    let moved = false;
    let timer: number | undefined;
    if (holdable && e.button === 0) {
      if (canPan) timer = window.setTimeout(() => !moved && setHeld(true), HOLD_DELAY);
      else setHeld(true);
    }
    const move = (ev: PointerEvent) => {
      if (!canPan) return;
      const dx = ev.clientX - start.x;
      const dy = ev.clientY - start.y;
      if (!moved && Math.hypot(dx, dy) < 4) return;
      if (!moved) {
        moved = true;
        window.clearTimeout(timer);
        setHeld(false);
        setPanning(true);
      }
      setView(clampPan({ pct: start.view.pct, u: start.view.u - (dx * dpr) / fw, v: start.view.v - (dy * dpr) / fh }, g, srcW, srcH));
    };
    trackPointer(move, () => {
      window.clearTimeout(timer);
      setHeld(false);
      setPanning(false);
    });
  };

  // Double-click: from farthest out to 100% (or 200% if 100% is already the
  // farthest out) at the pointer; from anywhere else, back out.
  const onDoubleClick = (e: React.MouseEvent) => {
    const at = viewportAt(e.clientX, e.clientY);
    if (!at) return;
    if (!atMin) zoomTo(g.min, at.dx, at.dy);
    else zoomTo(g.min < 99.5 ? 100 : 200, at.dx, at.dy);
  };

  const dragSplit = (e: React.PointerEvent) => {
    e.stopPropagation();
    const el = stage.current;
    if (!el) return;
    trackPointer((ev) => {
      const r = el.getBoundingClientRect();
      setSplit(Math.min(95, Math.max(5, ((ev.clientX - r.left) / r.width) * 100)));
    });
  };

  // The frame, centred in its viewing area, sized in percent of it, moved by the pan.
  const layer: CSSProperties = {
    width: `${wf * 100}%`,
    height: `${hf * 100}%`,
    transform: `translate(calc(-50% - ${shownView.u * 100}%), calc(-50% - ${shownView.v * 100}%))`,
  };
  const zoomed = (frame: ReactNode) => (
    <div className={percent >= 200 ? "zoom-layer pixels" : "zoom-layer"} style={layer}>
      {frame}
    </div>
  );

  const label = (st: number) => (Math.abs(st - g.fit) < 0.01 ? `Fit (${Math.round(st)}%)` : `${Math.round(st)}%`);
  const current = stops.find((st) => Math.abs(st - percent) < 0.5);
  const zoomOptions = stops.map((st) => ({ value: String(st), label: label(st) }));
  const zoomValue = current !== undefined ? String(current) : "custom";
  if (zoomValue === "custom") zoomOptions.push({ value: "custom", label: `${Math.round(percent)}%` });

  return (
    <div className="preview">
      <div className="bar">
        <div className="bar-title">
          <Eyebrow>PREVIEW</Eyebrow>
          <h2>
            {sourceName.replace(/\.[^.]+$/, "")} · frame <span className="num">{p.frame.toLocaleString("en-US")}</span>
          </h2>
        </div>
        <div className="zoom-controls" title="Zoom, as a percentage of the source's pixels. Scroll on the picture to zoom.">
          <button className="icon-btn" onClick={zoomOut} disabled={atMin} aria-label="Zoom out" title="Zoom out (Ctrl+-)">
            <Minus size={14} />
          </button>
          <Select
            label="Zoom"
            value={zoomValue}
            options={zoomOptions}
            onChange={(v) => v !== "custom" && zoomTo(Number(v))}
          />
          <button className="icon-btn" onClick={zoomIn} disabled={percent >= MAX_PERCENT - 0.5} aria-label="Zoom in" title="Zoom in (Ctrl+=)">
            <Plus size={14} />
          </button>
        </div>
        <Segmented<CompareMode>
          value={mode}
          onChange={onMode}
          options={[
            { value: "split", label: "Split", icon: <SquareSplitHorizontal size={13} /> },
            { value: "side", label: "Side by side", icon: <Columns2 size={13} /> },
            { value: "source", label: "Source", icon: <Image size={13} /> },
            { value: "result", label: "Result", icon: <ImageUpscale size={13} /> },
          ]}
        />
      </div>

      <div
        ref={stage}
        className={`stage mode-${mode}${holdable ? " holdable" : ""}${canPanAtAll ? " zoomed" : ""}${panning ? " panning" : ""}`}
        onPointerDown={onPointerDown}
        onDoubleClick={onDoubleClick}
        onAuxClick={(e) => e.button === 1 && e.preventDefault()}
      >
        {mode === "split" && (
          <div className="vp">
            <div className="clip" style={{ clipPath: `inset(0 ${100 - split}% 0 0)` }}>
              {zoomed(<div className="frame frame-source" />)}
            </div>
            <div className="clip" style={{ clipPath: `inset(0 0 0 ${split}%)` }}>
              {zoomed(<div className="frame frame-result" />)}
            </div>
            <div className="split-line" style={{ left: `${split}%` }} onPointerDown={dragSplit} role="separator" aria-label="Drag to compare">
              <span className="split-knob">↔</span>
            </div>
            <span className="cap cap-l">SOURCE · {dims(p.source_size)}</span>
            <span className="cap cap-r">RESULT · {dims(p.result_size)}</span>
          </div>
        )}
        {mode === "side" && (
          <div className="side-by-side">
            {(["source", "result"] as const).map((which) => (
              <div className="vp" key={which}>
                {zoomed(<div className={`frame frame-${which}`} />)}
                <span className="cap cap-l">
                  {which.toUpperCase()} · {dims(which === "source" ? p.source_size : p.result_size)}
                </span>
              </div>
            ))}
          </div>
        )}
        {holdable && (
          <div className="vp">
            {zoomed(<div className={`frame frame-${shown}`} />)}
            <span className={held ? "cap cap-l cap-held" : "cap cap-l"}>
              {shown.toUpperCase()} · {dims(shown === "source" ? p.source_size : p.result_size)}
              {held && " · HOLDING"}
            </span>
          </div>
        )}
        <span className="stage-note">
          {holdable ? `Hold to see the ${mode === "source" ? "result" : "source"} · ` : ""}
          Scroll to zoom{canPanAtAll ? " · drag to move" : ""} · placeholder frame
        </span>
      </div>

      <div className="timeline">
        <button className="icon-btn" aria-label="Step one frame back" title="Step one frame back (Left)" onClick={() => notWired("Frame stepping", "milestone 3")}>
          <ChevronLeft size={14} />
        </button>
        <span className="num">{p.position}</span>
        <div
          className="track"
          onClick={() => notWired("Scrubbing", "milestone 3")}
          role="slider"
          aria-label="Position"
          aria-valuenow={Math.round(p.playhead * 100)}
          aria-valuemin={0}
          aria-valuemax={100}
          tabIndex={0}
        >
          <b style={{ left: `${p.trim[0] * 100}%`, right: `${100 - p.trim[1] * 100}%` }} title="Trim range" />
          <u style={{ left: `${p.playhead * 100}%` }} />
        </div>
        <span className="num">{p.duration}</span>
        <button className="icon-btn" aria-label="Step one frame forward" title="Step one frame forward (Right)" onClick={() => notWired("Frame stepping", "milestone 3")}>
          <ChevronRight size={14} />
        </button>
      </div>
    </div>
  );
});
