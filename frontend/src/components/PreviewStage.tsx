import { memo, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { ChevronLeft, ChevronRight, Columns2, Image, ImageUpscale, LoaderCircle, Minus, Plus, SquareSplitHorizontal, X } from "lucide-react";
import { trackPointer } from "../lib/pointer";
import { useProgress } from "../lib/progress";
import { usePreview } from "../lib/usePreview";
import type { Recipe, Source } from "../lib/types";
import { Eyebrow, Segmented, Select } from "./controls";

export type CompareMode = "split" | "side" | "source" | "result";

const MODES: CompareMode[] = ["split", "side", "source", "result"];

/** A frame number as a time in the file: 1:23.456, or 1:02:03.456 past an hour. */
export function timecode(frame: number, fps: [number, number]): string {
  const total = (frame * fps[1]) / fps[0];
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const sec = (total % 60).toFixed(3).padStart(6, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

/** A picture drawn into a canvas the size of its pixels; the zoom layer scales it. */
function FrameCanvas({ bitmap }: { bitmap?: ImageBitmap }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useLayoutEffect(() => {
    const c = ref.current;
    if (!c || !bitmap) return;
    if (c.width !== bitmap.width || c.height !== bitmap.height) {
      c.width = bitmap.width;
      c.height = bitmap.height;
    }
    c.getContext("2d")?.drawImage(bitmap, 0, 0);
  }, [bitmap]);
  if (!bitmap) return <div className="frame frame-empty" />;
  return <canvas ref={ref} className="frame frame-canvas" />;
}

/** Zoom steps for the buttons and menu, as a percentage of the result's real pixels. */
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
 * `pct` is the zoom as a percentage of the result's real pixels (100 = one result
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
/** The zoom and place, kept while another editor (tracks, encode) is open in the preview's place. */
let rememberedView: View = HOME;
/** Each file's result size, last seen, so zoom does not jump while its first frame is on its way. */
const lastResultSize = new Map<string, [number, number]>();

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

const dims = ([w, h]: [number, number]) => `${w}×${h}`;

/** A size in bytes as people read it: 850 MB, 1.2 GB. */
function formatBytes(n: number): string {
  if (n >= 1e9) return `${(n / 1e9).toFixed(1)} GB`;
  return `${Math.round(n / 1e6)} MB`;
}

/**
 * The frame preview: the selected file's source picture and the recipe's result, as the encoder would get
 * it, with zoom, compare modes, a scrub bar and the trim. Frames come from the core's preview worker.
 * Memoised: progress ticks and edits elsewhere do not re-render it.
 */
export const PreviewStage = memo(function PreviewStage({
  source,
  recipe,
  frame,
  onFrame,
  onTrim,
  mode,
  onMode,
  gpuBusy = false,
  encodePreview = false,
}: {
  gpuBusy?: boolean;
  /** Preview Encode: compare the result before encoding with the encoded one. */
  encodePreview?: boolean;
  source: Source;
  recipe: Recipe;
  frame: number;
  onFrame: (frame: number) => void;
  onTrim: (trim: [number, number] | undefined) => void;
  mode: CompareMode;
  onMode: (m: CompareMode) => void;
}) {
  const total = Math.max(1, source.frames ?? 1);
  const fps = source.fps ?? [24, 1];
  const at = Math.max(0, Math.min(frame, total - 1));
  const live = useProgress();
  const indexed = live.index[source.id] ?? source.index ?? -1;
  // Once the file is indexed, the frame is asked for again: exact now, not found by time.
  // Asked again when the file has been indexed (exact now), and when a GPU job ends (models come back).
  const encodeOn = encodePreview && recipe.encode.enabled;
  const { shown, error, busy, encoding } = usePreview(source.id, at, recipe, true, (indexed >= 100 ? 1 : 0) + (gpuBusy ? 2 : 0), encodeOn);
  // Only show a frame of this file: switching files keeps the old picture until the new one is ready.
  const current = shown && shown.sourceId === source.id ? shown : null;
  const meta = current?.meta;
  const [split, setSplit] = useState(50);
  const [held, setHeld] = useState(false);
  // Kept while another editor is open, so coming back finds the same zoom and place.
  const [view, setView] = useState<View>(() => rememberedView);
  useEffect(() => {
    rememberedView = view;
  }, [view]);
  const [panning, setPanning] = useState(false);
  const [stageSize, setStageSize] = useState({ w: 0, h: 0 }); // screen pixels
  const stage = useRef<HTMLDivElement>(null);

  // A/B: in Source or Result view, click and hold to see the other one.
  const holdable = mode === "source" || mode === "result";
  const showing = holdable && held ? (mode === "source" ? "result" : "source") : mode;

  const [srcW, srcH] = source.size && source.size[0] ? source.size : [1920, 1080];
  const scale = meta?.scale ?? 1;
  const resultSize: [number, number] = current?.result
    ? [current.result.width * scale, current.result.height * scale]
    : [srcW, srcH];
  const sourceSize: [number, number] = [srcW, srcH];
  // Zoom is measured against the result's pixels (100% = one result pixel per screen pixel); the source is
  // drawn at the same size beside it. Until this file's result has arrived, the last size seen is used.
  if (current?.result) lastResultSize.set(source.id, resultSize);
  const [refW, refH] = current?.result ? resultSize : (lastResultSize.get(source.id) ?? sourceSize);
  // The two pictures compared: source and result, or with Preview Encode, the result before and after the
  // encoder (the result stands in until the encoded frame arrives).
  const stats = current?.encodeStats;
  const before = encodeOn ? current?.result : current?.source;
  const after = encodeOn ? (current?.encoded ?? current?.result) : current?.result;
  const beforeSize = encodeOn ? resultSize : sourceSize;
  const beforeLabel = encodeOn ? "RESULT" : "SOURCE";
  const afterLabel = !encodeOn
    ? "RESULT"
    : current?.encoded && stats
      ? `ENCODED · ${(stats.kbps / 1000).toFixed(1)} Mb/s`
      : encoding || busy
        ? "ENCODING…"
        : "NOT ENCODED YET";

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
  const fit = Math.min(vw / refW, vh / refH) * 100;
  const g: Geometry = { vw, vh, fit, min: measured ? Math.min(100, fit) : 100 };
  const shownView = clampPan(view, g, refW, refH);
  const percent = effective(shownView, g);
  const atMin = percent <= g.min + 0.25;
  // Frame size as a fraction of the viewing area (CSS percentages, so no unit maths).
  const wf = measured ? (refW * percent) / 100 / vw : 1;
  const hf = measured ? (refH * percent) / 100 / vh : 1;
  const canPanAtAll = measured && (wf > 1.0001 || hf > 1.0001);

  // Zoom to `target`, keeping the point at (dx, dy) screen pixels from the
  // viewing area's centre where it is.
  const zoomTo = (target: number, dx = 0, dy = 0) =>
    setView((cur) => {
        const from = clampPan(cur, g, refW, refH);
        const p1 = effective(from, g);
        const p2 = Math.max(g.min, Math.min(MAX_PERCENT, target));
        const fw1 = (refW * p1) / 100, fh1 = (refH * p1) / 100;
        const fw2 = (refW * p2) / 100, fh2 = (refH * p2) / 100;
        const next: View = {
          pct: p2 <= g.min + 0.01 ? "out" : p2,
          u: from.u + dx / fw1 - dx / fw2,
          v: from.v + dy / fh1 - dy / fh2,
        };
        return clampPan(next, g, refW, refH);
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
  const second = Math.max(1, Math.round(fps[0] / fps[1]));
  const trim = source.trim;
  const setTrim = (first: number, last: number) => onTrim(first <= 0 && last >= total - 1 ? undefined : [first, last]);
  shortcutRef.current = (id) => {
    if (id === "zoom_in") zoomIn();
    else if (id === "zoom_out") zoomOut();
    else if (id === "zoom_reset") zoomTo(100);
    else if (id === "frame_back") onFrame(Math.max(0, at - 1));
    else if (id === "frame_forward") onFrame(Math.min(total - 1, at + 1));
    else if (id === "second_back") onFrame(Math.max(0, at - second));
    else if (id === "second_forward") onFrame(Math.min(total - 1, at + second));
    else if (id === "trim_start") setTrim(at, trim && trim[1] >= at ? trim[1] : total - 1);
    else if (id === "trim_end") setTrim(trim && trim[0] <= at ? trim[0] : 0, at);
    else if (id === "trim_clear") onTrim(undefined);
    else if (id === "compare_mode") onMode(MODES[(MODES.indexOf(mode) + 1) % MODES.length]);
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
    const fw = (refW * percent) / 100;
    const fh = (refH * percent) / 100;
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
      setView(clampPan({ pct: start.view.pct, u: start.view.u - (dx * dpr) / fw, v: start.view.v - (dy * dpr) / fh }, g, refW, refH));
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
  const atStop = stops.find((st) => Math.abs(st - percent) < 0.5);
  const zoomOptions = stops.map((st) => ({ value: String(st), label: label(st) }));
  const zoomValue = atStop !== undefined ? String(atStop) : "custom";
  if (zoomValue === "custom") zoomOptions.push({ value: "custom", label: `${Math.round(percent)}%` });

  return (
    <div className="preview">
      <div className="bar">
        <div className="bar-title">
          <Eyebrow>PREVIEW</Eyebrow>
          <h2>
            {source.name.replace(/\.[^.]+$/, "")} · frame <span className="num">{at.toLocaleString("en-US")}</span>
            <span className="muted"> of {(total - 1).toLocaleString("en-US")}</span>
          </h2>
        </div>
        <div className="zoom-controls" title="Zoom, as a percentage of the result's pixels. Scroll on the picture to zoom.">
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
            { value: "source", label: encodeOn ? "Result" : "Source", icon: <Image size={13} /> },
            { value: "result", label: encodeOn ? "Encoded" : "Result", icon: <ImageUpscale size={13} /> },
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
              {zoomed(<FrameCanvas bitmap={before} />)}
            </div>
            <div className="clip" style={{ clipPath: `inset(0 0 0 ${split}%)` }}>
              {zoomed(<FrameCanvas bitmap={after} />)}
            </div>
            <div className="split-line" style={{ left: `${split}%` }} onPointerDown={dragSplit} role="separator" aria-label="Drag to compare">
              <span className="split-knob">↔</span>
            </div>
            <span className="cap cap-l">
              {beforeLabel} · {dims(beforeSize)}
            </span>
            <span className="cap cap-r">
              {afterLabel} · {dims(resultSize)}
            </span>
          </div>
        )}
        {mode === "side" && (
          <div className="side-by-side">
            {(["source", "result"] as const).map((which) => (
              <div className="vp" key={which}>
                {zoomed(<FrameCanvas bitmap={which === "source" ? before : after} />)}
                <span className="cap cap-l">
                  {which === "source" ? beforeLabel : afterLabel} · {dims(which === "source" ? beforeSize : resultSize)}
                </span>
              </div>
            ))}
          </div>
        )}
        {holdable && (
          <div className="vp">
            {zoomed(<FrameCanvas bitmap={showing === "source" ? before : after} />)}
            <span className={held ? "cap cap-l cap-held" : "cap cap-l"}>
              {showing === "source" ? beforeLabel : afterLabel} · {dims(showing === "source" ? beforeSize : resultSize)}
              {held && " · HOLDING"}
            </span>
          </div>
        )}
        <div className="stage-messages">
          {error && <div className="stage-msg danger">{error}</div>}
          {!error && meta?.message && <div className="stage-msg danger">Result not shown: {meta.message}</div>}
          {meta?.gpuBusy && (
            <div className="stage-msg">A job is using the GPU, so the model is shown as a plain enlargement until it finishes.</div>
          )}
          {meta && !meta.gpuBusy && meta.standIns.length > 0 && (
            <div className="stage-msg">
              No engine yet for {meta.standIns.join(", ")}: the model is shown as a plain enlargement. Its engine is built before the first job, or with
              Build now in the Model layer.
            </div>
          )}
        </div>
        {busy && (
          <span className="stage-busy" title="Rendering the frame">
            <LoaderCircle size={14} />
          </span>
        )}
        <span className="stage-note">
          {encodeOn && stats && current?.encoded && (
            <span title="From the encoded second around this frame. Quiet and busy scenes compress very differently, so this is a rough guide.">
              About {formatBytes(stats.estimate)} for the whole file at this rate ·{" "}
            </span>
          )}
          {holdable ? `Hold to see the ${encodeOn ? (mode === "source" ? "encoded" : "result") : mode === "source" ? "result" : "source"} · ` : ""}
          Scroll to zoom{canPanAtAll ? " · drag to move" : ""}
          {meta?.approx && (
            <span title="Until the file is indexed, frames are found by time: quick, but now and then one frame off the number a job uses. Trims set now still work.">
              {" · "}
              {indexed > 0 && indexed < 100 ? `indexing ${indexed}%` : "not indexed yet"}
            </span>
          )}
        </span>
      </div>

      <div className="timeline">
        <button className="icon-btn" aria-label="Step one frame back" title="Step one frame back (Left; Shift+Left for a second)" onClick={() => onFrame(Math.max(0, at - 1))} disabled={at <= 0}>
          <ChevronLeft size={14} />
        </button>
        <span className="num time">{timecode(at, fps)}</span>
        <Scrubber total={total} frame={at} trim={trim} onFrame={onFrame} />
        <span className="num time muted">{timecode(total, fps)}</span>
        <button className="icon-btn" aria-label="Step one frame forward" title="Step one frame forward (Right; Shift+Right for a second)" onClick={() => onFrame(Math.min(total - 1, at + 1))} disabled={at >= total - 1}>
          <ChevronRight size={14} />
        </button>
        <span className="trim-controls">
          <button className="btn small" title="Start the output at this frame (I)" onClick={() => shortcutRef.current("trim_start")}>
            In{trim ? ` ${timecode(trim[0], fps)}` : ""}
          </button>
          <button className="btn small" title="End the output at this frame (O)" onClick={() => shortcutRef.current("trim_end")}>
            Out{trim ? ` ${timecode(trim[1], fps)}` : ""}
          </button>
          {trim && (
            <button className="icon-btn" title="Clear the trim: keep the whole file (Shift+X)" aria-label="Clear the trim" onClick={() => onTrim(undefined)}>
              <X size={14} />
            </button>
          )}
        </span>
      </div>
    </div>
  );
});

/** The scrub bar: click or drag to go to a frame. The trim is shaded, and the keys step through frames. */
function Scrubber({ total, frame, trim, onFrame }: { total: number; frame: number; trim?: [number, number]; onFrame: (n: number) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const last = Math.max(1, total - 1);
  const frameAt = (clientX: number) => {
    const r = ref.current?.getBoundingClientRect();
    if (!r || r.width <= 0) return frame;
    return Math.round(Math.max(0, Math.min(1, (clientX - r.left) / r.width)) * last);
  };
  return (
    <div
      ref={ref}
      className="track"
      role="slider"
      aria-label="Position"
      aria-valuenow={frame}
      aria-valuemin={0}
      aria-valuemax={last}
      tabIndex={0}
      onPointerDown={(e) => {
        if (e.button !== 0) return;
        e.preventDefault();
        (e.currentTarget as HTMLElement).focus();
        onFrame(frameAt(e.clientX));
        trackPointer((ev) => onFrame(frameAt(ev.clientX)));
      }}
      onKeyDown={(e) => {
        const step = e.shiftKey ? Math.max(1, Math.round(total / 100)) : 1;
        let next: number | null = null;
        if (e.key === "ArrowLeft") next = frame - step;
        else if (e.key === "ArrowRight") next = frame + step;
        else if (e.key === "Home") next = 0;
        else if (e.key === "End") next = last;
        else if (e.key === "PageUp") next = frame - Math.round(total / 10);
        else if (e.key === "PageDown") next = frame + Math.round(total / 10);
        if (next === null) return;
        e.preventDefault();
        onFrame(Math.max(0, Math.min(last, next)));
      }}
    >
      {trim && <b style={{ left: `${(trim[0] / last) * 100}%`, right: `${100 - (trim[1] / last) * 100}%` }} title="Kept by the trim" />}
      <u style={{ left: `${(frame / last) * 100}%` }} />
    </div>
  );
}
