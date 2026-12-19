/** A frame number as a time in the file: 1:23.456, or 1:02:03.456 past an hour. */
export function timecode(frame: number, fps: [number, number]): string {
  const total = (frame * fps[1]) / fps[0];
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const sec = (total % 60).toFixed(3).padStart(6, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

/** Scrub bar bounds: the whole file, or the current trim when zoomed in. */
export interface TimelineRange {
  start: number;
  end: number;
}

/** Frame range shown across the full width of the scrub bar. */
export function timelineRange(total: number, trim: [number, number] | undefined, zoomed: boolean): TimelineRange {
  const last = Math.max(0, total - 1);
  if (!zoomed || !trim) return { start: 0, end: last };
  const start = Math.max(0, Math.min(last, trim[0]));
  const end = Math.max(start, Math.min(last, trim[1]));
  return { start, end };
}

/** Keep a frame inside the active scrub bar range. */
export function clampFrame(frame: number, range: TimelineRange): number {
  return Math.max(range.start, Math.min(range.end, frame));
}

/** Convert a pointer fraction (0..1) along the scrub bar into a frame number inside ``range``. */
export function frameFromFraction(fraction: number, range: TimelineRange): number {
  const f = Math.max(0, Math.min(1, fraction));
  return range.start + Math.round(f * (range.end - range.start));
}

/** Position of ``frame`` along the scrub bar, in percent (0..100). */
export function framePercent(frame: number, range: TimelineRange): number {
  const span = range.end - range.start;
  if (span <= 0) return 50;
  return ((clampFrame(frame, range) - range.start) / span) * 100;
}

/** Off-screen chapters must disappear instead of piling up at the ends of a zoomed trim. */
export function chapterMarkers(chapters: { frame: number; title: string }[], range: TimelineRange) {
  return chapters
    .filter(({ frame }) => frame >= range.start && frame <= range.end)
    .map(({ frame, title }) => ({ frame, title, percent: framePercent(frame, range) }));
}

/** Use the same inclusive endpoints as the job, independent of preview zoom. */
export function trimNotice(trim: [number, number] | undefined, frames?: number, fps?: [number, number], clearKey?: string): string {
  if (!trim) return "";
  const { start, end } = frames ? timelineRange(frames, trim, true) : { start: trim[0], end: trim[1] };
  if (frames && start === 0 && end === frames - 1) return "";
  const range = fps ? `${timecode(start, fps)}–${timecode(end, fps)}` : `frames ${start}–${end}`;
  const kept = start === end ? (fps ? `one frame at ${timecode(start, fps)}` : `frame ${start} only`) : range;
  const clear = clearKey ? `press ${clearKey} in the preview` : "click × beside Out in the preview";
  return `Trimmed to ${kept}. Select this file and ${clear} to keep the whole video.`;
}
