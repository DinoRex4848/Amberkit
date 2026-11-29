/**
 * Renaming several episodes at once with a pattern, as a file manager's bulk rename does.
 *
 *   Jujutsu Kaisen S02E##     ->  Jujutsu Kaisen S02E01, S02E02, ...
 *
 * - A run of ``#`` is a number, counting up from the start number, one per file in list order, padded with
 *   zeros to the run's length (``###`` gives 001). ``\#`` is a plain ``#``.
 * - ``{name}`` is the source's file name without its extension, ``{title}`` the source's title.
 * - ``{season}`` and ``{episode}`` are the numbers found in the source's name (S01E05, 1x05, E05, " - 05"),
 *   padded to two digits (``{episode:3}`` pads to three); empty when the name has none.
 */

export interface RenameFile {
  /** The source's file name, with or without its extension. */
  name: string;
  /** The source's own title ("" when it has none). */
  title: string;
}

const pad = (n: number, width: number) => String(n).padStart(width, "0");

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

/** The name a pattern gives the file at ``index`` (0 for the first) of a list numbered from ``start``. */
export function expand(pattern: string, file: RenameFile, index: number, start = 1): string {
  const found = episodeOf(file.name);
  const stem = file.name.replace(/\.[^.]+$/, "");
  let out = "";
  for (let i = 0; i < pattern.length; ) {
    const c = pattern[i];
    if (c === "\\" && pattern[i + 1] === "#") {
      out += "#";
      i += 2;
    } else if (c === "#") {
      let width = 0;
      while (pattern[i] === "#") {
        width++;
        i++;
      }
      out += pad(start + index, width);
    } else if (c === "{") {
      const end = pattern.indexOf("}", i);
      const token = end > i ? pattern.slice(i + 1, end) : "";
      const [key, size] = token.split(":");
      const width = Math.max(1, Math.min(6, Number(size) || 2));
      let value: string | null = null;
      if (key === "name") value = stem;
      else if (key === "title") value = file.title;
      else if (key === "season") value = found.season === undefined ? "" : pad(found.season, width);
      else if (key === "episode") value = found.episode === undefined ? "" : pad(found.episode, width);
      if (value === null) {
        out += c; // not a placeholder: kept as typed
        i++;
      } else {
        out += value;
        i = end + 1;
      }
    } else {
      out += c;
      i++;
    }
  }
  return out;
}

/** Whether a pattern uses anything that changes from file to file (else every file would get one name). */
export function varies(pattern: string): boolean {
  return /(^|[^\\])#/.test(pattern) || /\{(name|title|season|episode)(:\d+)?\}/.test(pattern);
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
