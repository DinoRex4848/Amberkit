import type { Source, TrackLayout } from "./types";

export type Names = Record<string, { name?: string; title?: string; drop?: string[] }>;

/** What Tracks & names sets for each file: typed output names and titles (empty boxes keep the source's),
 *  and the tracks unticked in its layout, which are left out. */
export function namesOf(sources: Source[], layouts: TrackLayout[]): Names {
  const out: Names = {};
  for (const s of sources) {
    const name = s.outName?.trim();
    const title = s.outTitle?.trim();
    const drop = layouts.find((l) => l.id === s.layout)?.tracks.filter((t) => !t.keep).map((t) => t.id) ?? [];
    if (name || title || drop.length)
      out[s.id] = { ...(name ? { name } : {}), ...(title ? { title } : {}), ...(drop.length ? { drop } : {}) };
  }
  return out;
}

