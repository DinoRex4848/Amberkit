import { useShortcuts } from "../lib/shortcuts";
import { memo, useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { ChevronLeft, ChevronRight, Columns2, Copy, Image, ImageUpscale, LoaderCircle, Minus, Plus, SquareSplitHorizontal, X, ZoomIn, ZoomOut } from "lucide-react";
import { api } from "../lib/api";
import { useMenu, type MenuItem } from "../lib/menu";
import { useNotify } from "../lib/notify";
import { trackPointer } from "../lib/pointer";
import { previewCrop } from "../lib/previewCrop";
import { useProgress } from "../lib/progress";
import { chapterMarkers, clampFrame, frameFromFraction, framePercent, timecode, timelineRange, type TimelineRange } from "../lib/timeline";
import { usePreview } from "../lib/usePreview";
import type { PreviewFrame, Recipe, Source } from "../lib/types";
import { Eyebrow, Segmented, Select } from "./controls";

export type CompareMode = "split" | "side" | "source" | "result";

const MODES: CompareMode[] = ["split", "side", "source", "result"];

/** Crop only the comparison canvas. The full source bitmap stays available for copying. */
function FrameCanvas({ bitmap, rect }: { bitmap?: ImageBitmap; rect?: PreviewFrame["sourceRect"] }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useLayoutEffect(() => {
    const c = ref.current;
    if (!c || !bitmap) return;
    const { region, size: [width, height] } = previewCrop(bitmap.width, bitmap.height, rect);
    if (c.width !== width || c.height !== height) {
      c.width = width;
      c.height = height;
    }
    c.getContext("2d")?.drawImage(bitmap, ...region, 0, 0, width, height);
  }, [bitmap, rect]);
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
 * area, as fractions of the frame from its center (0, 0 = the middle).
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
 * The next zoom from `from` toward `to`, never jumping over Fit or 100%:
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

/** Snapshot a bitmap's pixels into a lossless PNG blob (reads the bitmap synchronously before awaiting). */
function bitmapToPng(bitmap: ImageBitmap): Promise<Blob> {
  const canvas = document.createElement("canvas");
  canvas.width = bitmap.width;
  canvas.height = bitmap.height;
  const ctx = canvas.getContext("2d");
  if (!ctx) return Promise.reject(new Error("Could not prepare the image."));
  ctx.drawImage(bitmap, 0, 0);
  return new Promise<Blob>((resolve, reject) => {
    canvas.toBlob((blob) => {
      if (blob) resolve(blob);
      else reject(new Error("Could not encode the frame as PNG."));
    }, "image/png");
  });
}

/** A size in bytes as people read it: 850 MB, 1.2 GB. */
function formatBytes(n: number): string {
  if (n >= 1e9) return `${(n / 1e9).toFixed(1)} GB`;
  return `${Math.round(n / 1e6)} MB`;
}

/**
 * The frame preview: the selected file's source picture and the recipe's result, as the encoder would get
 * it, with zoom, compare modes, a scrub bar and the trim. Frames come from the core's preview worker.
 * Memoized: progress ticks and edits elsewhere do not re-render it.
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
  native = false,
}: {
  gpuBusy?: boolean;
  /** Preview Encode: compare the result before encoding with the encoded one. */
  encodePreview?: boolean;
  /** Running inside the Amberkit desktop window (native clipboard supports pasting into folders too). */
  native?: boolean;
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
  const [trimZoom, setTrimZoom] = useState(false);
  // Kept while another editor is open, so coming back finds the same zoom and place.
  const [view, setView] = useState<View>(() => rememberedView);
  useEffect(() => {
    rememberedView = view;
  }, [view]);
  const [panning, setPanning] = useState(false);
  const [stageSize, setStageSize] = useState({ w: 0, h: 0 }); // screen pixels
  const stage = useRef<HTMLDivElement>(null);
  const { openMenu } = useMenu();
  const { keys, hint } = useShortcuts();
  const notify = useNotify();

  // A/B: in Source or Result view, click and hold to see the other one.
  const holdable = mode === "source" || mode === "result";
  const showing = (mode === "source") !== held ? "source" : "result";

  const [srcW, srcH] = source.size && source.size[0] ? source.size : [1920, 1080];
  const scale = meta?.scale ?? 1;
  const resultSize: [number, number] = meta?.resultSize ?? (current?.result
    ? [current.result.width * scale, current.result.height * scale]
    : [srcW, srcH]);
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
  const sourceRect = encodeOn ? null : meta?.sourceRect;
  const beforeSize = encodeOn ? resultSize : previewCrop(srcW, srcH, sourceRect).size;
  const sourceLabel = meta?.sourceCorrected ? "CORRECTED SOURCE" : "SOURCE";
  const beforeLabel = encodeOn ? "RESULT" : sourceRect ? `${sourceLabel} · CROPPED` : sourceLabel;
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
  // Frame size as a fraction of the viewing area (CSS percentages, so no unit math).
  const wf = measured ? (refW * percent) / 100 / vw : 1;
  const hf = measured ? (refH * percent) / 100 / vh : 1;
  const canPanAtAll = measured && (wf > 1.0001 || hf > 1.0001);

  // Zoom to `target`, keeping the point at (dx, dy) screen pixels from the
  // viewing area's center where it is.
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
  const hasTrim = Boolean(trim);
  const zoomedToTrim = Boolean(trimZoom && trim);
  const range = timelineRange(total, trim, zoomedToTrim);
  useEffect(() => {
    setTrimZoom(false);
  }, [source.id, hasTrim]);
  useEffect(() => {
    if (!zoomedToTrim) return;
    const clamped = clampFrame(at, range);
    if (clamped !== at) onFrame(clamped);
  }, [zoomedToTrim, range.start, range.end, at, onFrame]);
  const toggleTrimZoom = () => {
    if (!trim) return;
    const next = !trimZoom;
    setTrimZoom(next);
    if (next) {
      const clamped = clampFrame(at, timelineRange(total, trim, true));
      if (clamped !== at) onFrame(clamped);
    }
  };
  const setTrim = (first: number, last: number) => onTrim(first <= 0 && last >= total - 1 ? undefined : [first, last]);
  shortcutRef.current = (id) => {
    if (id === "zoom_in") zoomIn();
    else if (id === "zoom_out") zoomOut();
    else if (id === "zoom_reset") zoomTo(100);
    else if (id === "frame_back") onFrame(Math.max(range.start, at - 1));
    else if (id === "frame_forward") onFrame(Math.min(range.end, at + 1));
    else if (id === "second_back") onFrame(Math.max(range.start, at - second));
    else if (id === "second_forward") onFrame(Math.min(range.end, at + second));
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

  /** The viewing area under the pointer, and the pointer's offset from its center in screen pixels. */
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

  const copySourceSize: [number, number] = current?.source ? [current.source.width, current.source.height] : sourceSize;
  const copyResultSize: [number, number] = current?.result ? [current.result.width, current.result.height] : resultSize;
  const copyEncodedSize: [number, number] = current?.encoded ? [current.encoded.width, current.encoded.height] : copyResultSize;
  const resultReady = Boolean(current?.result && !meta?.message);

  // Read the latest live bitmaps on click: a background refresh (indexing finishing, Preview Encode arriving)
  // can replace and close the bitmaps that were shown when the right-click menu opened.
  const latestRef = useRef({ current, at, name: source.name });
  latestRef.current = { current, at, name: source.name };

  const copyFrame = (kind: "source" | "result" | "encoded") => {
    const latest = latestRef.current;
    const bitmap = latest.current?.[kind];
    if (!bitmap) return;
    const size = dims([bitmap.width, bitmap.height]);
    const stem = latest.name.replace(/\.[^.]+$/, "");
    const label = kind === "source" && latest.current?.meta.sourceCorrected ? "corrected source" : kind;
    const fileName = `${stem} - frame ${latest.at} - ${label}`;
    let pngPromise: Promise<Blob>;
    try {
      pngPromise = bitmapToPng(bitmap);
    } catch (e) {
      notify.push("danger", "Could not copy the frame", e instanceof Error ? e.message : String(e));
      return;
    }
    const work = native
      ? pngPromise.then((blob) => api.copyImage(blob, fileName))
      : typeof ClipboardItem !== "undefined" && navigator.clipboard?.write
        ? navigator.clipboard.write([new ClipboardItem({ "image/png": pngPromise })])
        : Promise.reject(new Error("This browser does not allow copying images to the clipboard."));
    void work
      .then(() => notify.push("ok", `Copied ${label} frame (${size})`))
      .catch((e) => notify.push("danger", "Could not copy the frame", e instanceof Error ? e.message : String(e)));
  };

  const onContextMenu = (e: React.MouseEvent) => {
    const items: MenuItem[] = [
      {
        label: `Copy ${meta?.sourceCorrected ? "corrected source" : "source"} frame (${dims(copySourceSize)})`,
        icon: <Copy size={13} />,
        disabled: !current?.source,
        onSelect: () => copyFrame("source"),
      },
      {
        label: `Copy result frame (${dims(copyResultSize)})`,
        icon: <Copy size={13} />,
        disabled: !resultReady,
        onSelect: () => copyFrame("result"),
      },
    ];
    if (encodeOn) {
      items.push({
        label: `Copy encoded frame (${dims(copyEncodedSize)})`,
        icon: <Copy size={13} />,
        disabled: !current?.encoded,
        onSelect: () => copyFrame("encoded"),
      });
    }
    openMenu(e, items);
  };

  // The frame, centered in its viewing area, sized in percent of it, moved by the pan.
  const layer: CSSProperties = {
    width: `${wf * 100}%`,
    height: `${hf * 100}%`,
    transform: `translate(calc(-50% - ${shownView.u * 100}%), calc(-50% - ${shownView.v * 100}%))`,
  };
  const zoomed = (which: "source" | "result") => (
    <div className={percent >= 200 ? "zoom-layer pixels" : "zoom-layer"} style={layer}>
      <FrameCanvas bitmap={which === "source" ? before : after} rect={which === "source" ? sourceRect : null} />
    </div>
  );

  const label = (st: number) => (Math.abs(st - g.fit) < 0.01 ? `Fit (${Math.round(st)}%)` : `${Math.round(st)}%`);
  const stepTitle = (direction: "back" | "forward") => {
    const secondKey = keys[`second_${direction}`];
    const frame = `Step one frame ${direction}${hint(`frame_${direction}`)}`;
    return secondKey ? `${frame}. Press ${secondKey} to jump one second.` : frame;
  };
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
          <button className="icon-btn" onClick={zoomOut} disabled={atMin} aria-label="Zoom out" title={"Zoom out" + hint("zoom_out")}>
            <Minus size={14} />
          </button>
          <Select
            label="Zoom"
            value={zoomValue}
            options={zoomOptions}
            onChange={(v) => v !== "custom" && zoomTo(Number(v))}
          />
          <button className="icon-btn" onClick={zoomIn} disabled={percent >= MAX_PERCENT - 0.5} aria-label="Zoom in" title={"Zoom in" + hint("zoom_in")}>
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
        onContextMenu={onContextMenu}
        onAuxClick={(e) => e.button === 1 && e.preventDefault()}
      >
        {mode === "split" && (
          <div className="vp">
            <div className="clip" style={{ clipPath: `inset(0 ${100 - split}% 0 0)` }}>
              {zoomed("source")}
            </div>
            <div className="clip" style={{ clipPath: `inset(0 0 0 ${split}%)` }}>
              {zoomed("result")}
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
                {zoomed(which)}
                <span className="cap cap-l">
                  {which === "source" ? beforeLabel : afterLabel} · {dims(which === "source" ? beforeSize : resultSize)}
                </span>
              </div>
            ))}
          </div>
        )}
        {holdable && (
          <div className="vp">
            {zoomed(showing)}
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

      <div className={trim ? "timeline trimmed" : "timeline"}>
        <button className="icon-btn" aria-label="Step one frame back" title={stepTitle("back")} onClick={() => onFrame(Math.max(range.start, at - 1))} disabled={at <= range.start}>
          <ChevronLeft size={14} />
        </button>
        <span className="num time">{timecode(at, fps)}</span>
        <Scrubber range={range} chapters={source.chapters} fps={fps} frame={at} trim={trim} zoomed={zoomedToTrim} onFrame={onFrame} />
        <span className="num time muted" title={zoomedToTrim ? `Trimmed length: ${timecode(range.end - range.start + 1, fps)}` : undefined}>
          {timecode(zoomedToTrim ? range.end : total, fps)}
        </span>
        <button className="icon-btn" aria-label="Step one frame forward" title={stepTitle("forward")} onClick={() => onFrame(Math.min(range.end, at + 1))} disabled={at >= range.end}>
          <ChevronRight size={14} />
        </button>
        <span className="trim-controls">
          {trim && (
            <button
              className={`icon-btn${zoomedToTrim ? " active" : ""}`}
              aria-label={zoomedToTrim ? "Show the whole timeline" : "Zoom timeline to the trimmed range"}
              aria-pressed={zoomedToTrim}
              title={zoomedToTrim ? "Show the whole timeline" : "Zoom timeline to the trimmed range"}
              onClick={toggleTrimZoom}
            >
              {zoomedToTrim ? <ZoomOut size={14} /> : <ZoomIn size={14} />}
            </button>
          )}
          <button className="btn small" title={"Start the output at this frame" + hint("trim_start")} onClick={() => shortcutRef.current("trim_start")}>
            In{trim && <span>{timecode(trim[0], fps)}</span>}
          </button>
          <button className="btn small" title={"End the output at this frame" + hint("trim_end")} onClick={() => shortcutRef.current("trim_end")}>
            Out{trim && <span>{timecode(trim[1], fps)}</span>}
          </button>
          {trim && (
            <button className="icon-btn" title={"Clear the trim and keep the whole file" + hint("trim_clear")} aria-label="Clear the trim" onClick={() => onTrim(undefined)}>
              <X size={14} />
            </button>
          )}
        </span>
      </div>
    </div>
  );
});

/** The scrub bar: click or drag to go to a frame. The trim is shaded, and the keys step through frames. */
function Scrubber({
  chapters = [],
  fps,
  range,
  frame,
  trim,
  zoomed,
  onFrame,
}: {
  chapters?: Source["chapters"];
  fps: [number, number];
  range: TimelineRange;
  frame: number;
  trim?: [number, number];
  zoomed: boolean;
  onFrame: (n: number) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const span = Math.max(1, range.end - range.start);
  const frameAt = (clientX: number) => {
    const r = ref.current?.getBoundingClientRect();
    if (!r || r.width <= 0) return frame;
    return frameFromFraction((clientX - r.left) / r.width, range);
  };
  const trimLeft = trim ? (zoomed ? 0 : framePercent(trim[0], range)) : 0;
  const trimRight = trim ? (zoomed ? 0 : 100 - framePercent(trim[1], range)) : 0;
  return (
    <div className="scrub-bar">
      {chapterMarkers(chapters, range).map(({ frame: start, title, percent }, index) => {
        const label = `${title} · ${timecode(start, fps)}`;
        return (
          <button
            key={`${start}-${index}`}
            type="button"
            className="chapter-marker"
            style={{ left: `${percent}%` }}
            title={label}
            aria-label={`Jump to ${label}`}
            onClick={() => {
              ref.current?.focus();
              onFrame(start);
            }}
          />
        );
      })}
      <div
        ref={ref}
        className="track"
        role="slider"
        aria-label="Position"
        aria-valuenow={frame}
        aria-valuemin={range.start}
        aria-valuemax={range.end}
        tabIndex={0}
        onPointerDown={(e) => {
          if (e.button !== 0) return;
          e.preventDefault();
          (e.currentTarget as HTMLElement).focus();
          onFrame(frameAt(e.clientX));
          trackPointer((ev) => onFrame(frameAt(ev.clientX)));
        }}
        onKeyDown={(e) => {
          const step = e.shiftKey ? Math.max(1, Math.round(span / 100)) : 1;
          let next: number | null = null;
          if (e.key === "ArrowLeft") next = frame - step;
          else if (e.key === "ArrowRight") next = frame + step;
          else if (e.key === "Home") next = range.start;
          else if (e.key === "End") next = range.end;
          else if (e.key === "PageUp") next = frame - Math.max(1, Math.round(span / 10));
          else if (e.key === "PageDown") next = frame + Math.max(1, Math.round(span / 10));
          if (next === null) return;
          e.preventDefault();
          onFrame(clampFrame(next, range));
        }}
      >
        {trim && <b style={{ left: `${trimLeft}%`, right: `${trimRight}%` }} title="Kept by the trim" />}
        <u style={{ left: `${framePercent(frame, range)}%` }} />
      </div>
    </div>
  );
}
