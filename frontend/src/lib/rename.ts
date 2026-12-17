/**
 * Batch renaming episodes, and reading episode numbers out of file names.
 *
 *   Attack on Titan S02E(26,37)   ->  Attack on Titan S02E26, S02E27 … S02E37
 *
 * A counter ``(start,end)`` counts up by one for each episode, starting at ``start`` and padded with zeros to
 * at least two digits (and to as many as ``end`` has). After ``end`` the counter has run out: the episodes
 * left over are not renamed. Anything else is kept as typed, parentheses without a comma ("(2019)") included.
 */

export interface RenameFile {
  /** The source's file name, with or without its extension. */
  name: string;
  /** The source's own title ("" when it has none). */
  title: string;
}

const pad = (n: number, width: number) => String(n).padStart(width, "0");

/** A counter: "(1,25)", spaces allowed inside. */
const COUNTER = /\(\s*(\d{1,6})\s*,\s*(\d{1,6})\s*\)/g;

/** Whether a pattern has a counter (else every episode would get the same name). */
export function hasCounter(pattern: string): boolean {
  return new RegExp(COUNTER.source).test(pattern);
}

/** The name a pattern gives the episode at ``index`` (0 for the first checked one), or undefined once a
 *  counter has passed its end. */
export function batchName(pattern: string, index: number): string | undefined {
  let past = false;
  const out = pattern.replace(COUNTER, (_, a: string, b: string) => {
    const [first, last] = [Number(a), Number(b)];
    const n = first + index;
    if (n > Math.max(first, last)) past = true;
    return pad(n, Math.max(2, a.length, b.length));
  });
  return past ? undefined : out;
}

/** Where new text goes in a box: in place of what it holds, or before or after it. */
export type Place = "replace" | "before" | "after";

/** Joins new text to what a box already holds, with " - " between them: "Jujutsu Kaisen E48" after which
 *  "Execution" goes gives "Jujutsu Kaisen E48 - Execution". An empty box just gets the new text. */
export function combine(existing: string, text: string, place: Place): string {
  const [old, add] = [existing.trim(), text.trim()];
  if (place === "replace" || !old) return add;
  if (!add) return old;
  return place === "before" ? `${add} - ${old}` : `${old} - ${add}`;
}

/** The season and episode numbers in a file name, when it has them. */
export function episodeOf(name: string): { season?: number; episode?: number } {
  const stem = name.replace(/\.[^.]+$/, "");
  let m = stem.match(/s(\d{1,3})[ ._-]*e(\d{1,4})/i);
  if (m) return { season: Number(m[1]), episode: Number(m[2]) };
  m = stem.match(/(?:^|[^\d])(\d{1,2})x(\d{1,4})(?!\d)/i);
  if (m) return { season: Number(m[1]), episode: Number(m[2]) };
  m = stem.match(/(?:^|[^a-z])(?:e|ep|episode)[ ._-]*(\d{1,4})(?!\d)/i);
  if (m) return { episode: Number(m[1]) };
  m = stem.match(/ - (\d{1,4})(?:v\d)?(?:[ ._[(]|$)/);
  if (m) return { episode: Number(m[1]) };
  return {};
}

/** A show's name guessed from a file, for looking up its episode titles: the part of its title (or else
 *  its file name) before the episode number, with dots and underscores read as spaces. */
export function showGuess(file: RenameFile): string {
  const clean = (t: string) =>
    t
      .replace(/\[[^\]]*\]|\([^)]*\)/g, " ")
      .replace(/[._]+/g, " ")
      .replace(/\s+/g, " ")
      .trim()
      .replace(/[\s\-–—:|]+$/, "");
  for (const text of [file.title, file.name.replace(/\.[^.]+$/, "")]) {
    if (!text) continue;
    const m = text.match(/^(.*?)(?:\bs\d{1,3}[ ._-]*e\d{1,4}|\b\d{1,2}x\d{1,4}\b|\s-\s\d{1,4}\b|\bep?\s?\d{1,4}\b)/i);
    const guess = clean(m ? m[1] : "");
    if (guess) return guess;
  }
  return clean(file.title || file.name.replace(/\.[^.]+$/, ""));
}
