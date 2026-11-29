import type { Source, TrackChoice, TrackLayout } from "./types";

export type Names = Record<string, { name?: string; title?: string; tracks?: TrackChoice[]; trim?: [number, number] }>;

/** Whether a file's arrangement does anything: leaves out, moves, renames or re-flags a track. */
export function tracksChanged(s: Source, layouts: TrackLayout[]): boolean {
  const found = layouts.find((l) => l.id === s.layout)?.tracks ?? [];
  const media = found.filter((t) => t.kind === "Audio" || t.kind === "Subtitles");
  return (s.tracks ?? []).some((c, i) => {
    if (!c.keep) return true;
    const t = found.find((x) => x.id === c.id);
    if (!t || t.kind === "Fonts" || t.kind === "Chapters") return false;
    return media[i]?.id !== c.id || (c.name ?? t.name) !== t.name || (c.lang ?? t.code) !== t.code || !!c.default !== t.default || !!c.forced !== t.forced;
  });
}

/** What Tracks & names sets for each file: typed output names and titles (empty boxes keep the source's),
 *  and its track arrangement when it changes anything. */
export function namesOf(sources: Source[], layouts: TrackLayout[]): Names {
  const out: Names = {};
  for (const s of sources) {
    const name = s.outName?.trim();
    const title = s.outTitle?.trim();
    const tracks = tracksChanged(s, layouts) ? s.tracks : undefined;
    if (name || title || tracks || s.trim)
      out[s.id] = { ...(name ? { name } : {}), ...(title ? { title } : {}), ...(tracks ? { tracks } : {}), ...(s.trim ? { trim: s.trim } : {}) };
  }
  return out;
}


/** A title made safe as a file name on Windows and Linux. */
export const cleanName = (text: string) =>
  text
    .replace(/[<>:"/\\|?*\u0000-\u001f]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/\.+$/, "");

export const stem = (name: string) => name.replace(/\.[^.]+$/, "");

/**
 * Typing mirrored into several boxes: the edit that turned ``before`` into ``after``, made at the same place in
 * ``other``. The place counts from the end when the edit was nearer the end (adding " (Remastered)" to names of
 * different lengths), otherwise from the start.
 */
export function mirrorEdit(before: string, after: string, other: string): string {
  let start = 0;
  while (start < before.length && start < after.length && before[start] === after[start]) start++;
  let tail = 0;
  while (tail < before.length - start && tail < after.length - start && before[before.length - 1 - tail] === after[after.length - 1 - tail]) tail++;
  const removed = before.length - start - tail;
  const inserted = after.slice(start, after.length - tail);
  const at = tail < start ? Math.max(0, other.length - tail - removed) : Math.min(start, other.length);
  return other.slice(0, at) + inserted + other.slice(Math.min(other.length, at + removed));
}
