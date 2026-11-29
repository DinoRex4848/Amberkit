import { Fragment, useEffect, useLayoutEffect, useRef, useState } from "react";
import { FakeCaret } from "./FakeCaret";
import { ChevronDown, ChevronUp, CircleAlert, FolderOpen, GripVertical, Info, Link2, ListOrdered, RotateCcw, Search, Unlink2 } from "lucide-react";
import { cleanName, mirrorEdit, stem } from "../lib/names";
import { episodeOf, expand, showGuess } from "../lib/rename";
import { api } from "../lib/api";
import { useNotify } from "../lib/notify";
import type { Project, Recipe, Source, TitleEpisode, TitleShow, Track, TrackChoice } from "../lib/types";


/** Layouts whose names and titles are linked, remembered while Amberkit is open, per folder. */
const linkedLayouts = new Map<string, Set<string>>();

/** A box's selection: where it started (``anchor``), the cursor (``head``), and its two ends in order. */
type Sel = { head: number; anchor: number; start: number; end: number };

/** Put ``text`` in place of the selection (or at the cursor), leaving the cursor after it. */
function replace(t: string, sel: { start: number; end: number }, text: string): [string, number] {
  return [t.slice(0, sel.start) + text + t.slice(sel.end), sel.start + text.length];
}

/** Where Ctrl+Left (and Ctrl+Backspace) stops: the start of the word before the cursor. */
function wordStart(text: string, at: number): number {
  let i = at;
  while (i > 0 && /\s/.test(text[i - 1])) i--;
  while (i > 0 && !/\s/.test(text[i - 1])) i--;
  return i;
}

/** Where Ctrl+Right (and Ctrl+Delete) stops: the end of the word after the cursor. */
function wordEnd(text: string, at: number): number {
  let i = at;
  while (i < text.length && /\s/.test(text[i])) i++;
  while (i < text.length && !/\s/.test(text[i])) i++;
  return i;
}
import { Checkbox, Eyebrow, Segmented, Select, Switch } from "./controls";

function Banner({ text }: { text: string }) {
  return (
    <div className="msg msg-info banner">
      <Info size={14} />
      <span>{text}</span>
    </div>
  );
}

/**
 * Centre editor for Tracks & names. Files in the selected group whose tracks
 * match share a layout; each layout gets its own pair of lists, one below the
 * other, and the panel scrolls when there are many. Files in other groups are
 * not shown: they have their own recipe.
 */
export function TracksEditor({
  project,
  group,
  onTracks,
  onNames,
  ext = "mkv",
  off,
  languages = [],
  titleService = "none",
}: {
  /** The title lookup service chosen in Settings ("none" until one is). */
  titleService?: string;
  project: Project;
  group: string;
  /** A layout's new arrangement, for every file of that layout in this group. */
  onTracks: (layout: string, tracks: TrackChoice[]) => void;
  /** Languages offered for tracks, Unknown first. */
  languages?: { code: string; name: string }[];
  /** Change output names and titles: a function from each file to its new names. */
  onNames: (ids: string[], fn: (s: Source) => Partial<Source>) => void;
  /** The output's extension, from the recipe's container. */
  ext?: string;
  /** Which of this part's choices the recipe does not use: the part, or one of its cards, is switched off. */
  off?: { tracks: boolean; names: boolean; part: boolean };
}) {
  const { push } = useNotify();
  // Layout ids (L1, L2…) are reused by every folder, so the links are kept per folder.
  const linkKey = project.path || project.name;
  const [linked, setLinked] = useState(() => new Set(linkedLayouts.get(linkKey)));
  useEffect(() => setLinked(new Set(linkedLayouts.get(linkKey))), [linkKey]);
  const [selected, setSelected] = useState<{ ids: string[]; anchor: string }>({ ids: [], anchor: "" });
  // Renaming several episodes with a pattern (or a pasted list), for one layout at a time; the boxes show
  // what each file would get until it is applied.
  const [rename, setRename] = useState<RenameState | null>(null);
  // The boxes the rename bar fills: titles looked up always go into titles.
  const renameField = rename ? (rename.mode === "lookup" ? "title" : rename.field) : null;
  const lastRename = useRef<Omit<RenameState, "layout">>({ field: "name", mode: "pattern", pattern: "", list: "", start: 1, lookup: LOOKUP_START });
  // Typing into several selected episodes at once: the column, the box with focus, and a cursor position in
  // each box. Every box keeps its own cursor, clamped to its own text, as in a file manager's multi-rename.
  // ``tick`` counts cursor changes: the drawn cursors restart their blink together on each one.
  // ``at`` is each box's cursor and ``from`` where its selection starts (the same place when nothing is
  // selected): Shift+arrows, Ctrl+A or dragging in the box with focus select text in every box.
  const [cursor, setCursor] = useState<{ field: "name" | "title"; focus: string; at: Record<string, number>; from: Record<string, number>; tick: number } | null>(null);
  // An input method (Japanese, Chinese, Korean…) composing a word in the box with focus: what the box held
  // and what was selected in it when it began. The word goes into every box once it is finished.
  const composing = useRef<{ before: string; start: number; end: number } | null>(null);
  // The text a finished composition left in the box with focus: some browsers report it once more as a
  // change afterwards, which must not be typed into the other boxes a second time.
  const composed = useRef<string | null>(null);
  const boxes = useRef<Record<string, HTMLInputElement | null>>({});
  // Click and drag down the file names to select a run of episodes, as in Sources.
  const drag = useRef<{ start: string; moved: boolean } | null>(null);
  useEffect(() => {
    const end = () => window.setTimeout(() => (drag.current = null), 0);
    window.addEventListener("pointerup", end);
    return () => window.removeEventListener("pointerup", end);
  }, []);
  const mirroring = cursor?.field ?? null;
  useLayoutEffect(() => {
    // The box with focus has its real cursor and selection where Amberkit put them.
    if (!cursor || composing.current) return;
    const el = boxes.current[`${cursor.field}:${cursor.focus}`];
    const at = cursor.at[cursor.focus];
    const from = cursor.from[cursor.focus] ?? at;
    if (el && document.activeElement === el && at !== undefined)
      el.setSelectionRange(Math.min(at, from), Math.max(at, from), at < from ? "backward" : "forward");
  });

  // Dragging across the box with focus (or Shift+clicking in it) selects the same characters in every box
  // while the mouse moves, not only when it is let go.
  useEffect(() => {
    if (!cursor) return;
    const onSelection = () => {
      const el = boxes.current[`${cursor.field}:${cursor.focus}`];
      if (!el || document.activeElement !== el || composing.current) return;
      const [a, b] = [el.selectionStart ?? 0, el.selectionEnd ?? 0];
      const [anchor, head] = el.selectionDirection === "backward" ? [b, a] : [a, b];
      if (cursor.at[cursor.focus] === head && (cursor.from[cursor.focus] ?? head) === anchor) return;
      const length = (id: string) => {
        const f = project.sources.find((x) => x.id === id);
        return f ? textOf(f, cursor.field).length : 0;
      };
      const ids = Object.keys(cursor.at);
      setCursor({
        ...cursor,
        tick: cursor.tick + 1,
        at: Object.fromEntries(ids.map((id) => [id, Math.min(head, length(id))])),
        from: Object.fromEntries(ids.map((id) => [id, Math.min(anchor, length(id))])),
      });
    };
    document.addEventListener("selectionchange", onSelection);
    return () => document.removeEventListener("selectionchange", onSelection);
  });

  const toggleLink = (layoutId: string, files: Source[]) => {
    const next = new Set(linked);
    if (next.has(layoutId)) next.delete(layoutId);
    else {
      next.add(layoutId);
      // From now on a title follows its name: names already typed become titles too.
      onNames(files.filter((f) => f.outName).map((f) => f.id), (f) => ({ outTitle: f.outName }));
    }
    linkedLayouts.set(linkKey, next);
    setLinked(next);
  };

  // Click selects one episode, Ctrl+click adds or removes one, Shift+click a run: as in Sources.
  const pick = (files: Source[], id: string, e: React.MouseEvent) => {
    const ids = files.map((f) => f.id);
    if (e.shiftKey && selected.anchor && ids.includes(selected.anchor)) {
      const [a, b] = [ids.indexOf(selected.anchor), ids.indexOf(id)].sort((x, y) => x - y);
      setSelected({ ids: ids.slice(a, b + 1), anchor: selected.anchor });
    } else if (e.ctrlKey || e.metaKey) {
      setSelected({ ids: selected.ids.includes(id) ? selected.ids.filter((x) => x !== id) : [...selected.ids, id], anchor: id });
    } else setSelected({ ids: [id], anchor: id });
  };

  const multi = (id: string) => selected.ids.length > 1 && selected.ids.includes(id);

  /** Typing in a name or title box. With several episodes selected, the same keystrokes go into all of
   *  their boxes in that column, at the same place, as a file manager's multi-rename does. */
  const type = (files: Source[], src: Source, field: "name" | "title", value: string, isLinked: boolean) => {
    const read = (f: Source) => (field === "name" ? (f.outName ?? "") : (f.outTitle ?? ""));
    const patch = (text: string): Partial<Source> =>
      field === "name"
        ? isLinked ? { outName: text, outTitle: text } : { outName: text }
        : isLinked ? { outTitle: text, outName: cleanName(text) } : { outTitle: text };
    // While an input method composes a word, only the box with focus changes: the finished word is put in
    // the others when the composition ends (``compositionEnd``).
    if (composing.current && multi(src.id)) {
      onNames([src.id], () => patch(value));
      return;
    }
    if (composed.current !== null) {
      const repeat = composed.current === value;
      composed.current = null;
      if (repeat) return;
    }
    const before = read(src);
    const targets = multi(src.id) ? files.filter((f) => selected.ids.includes(f.id)) : [src];
    for (const f of targets) {
      const text = f.id === src.id ? value : mirrorEdit(before, value, read(f));
      onNames([f.id], () => patch(text));
    }
  };

  /** What a box holds: what was typed, or else (once several are being edited) the name it showed. */
  const textOf = (f: Source, field: "name" | "title") => (field === "name" ? f.outName || stem(f.name) : f.outTitle || f.title || "");

  /** Entering a box: with several selected, each of their boxes shows the name it would get (nothing is
   *  written until something is typed), and every cursor starts at the end. A box outside the selection
   *  makes its row the only one selected. */
  const enter = (files: Source[], src: Source, field: "name" | "title") => {
    if (!multi(src.id)) {
      if (!selected.ids.includes(src.id)) setSelected({ ids: [src.id], anchor: src.id });
      setCursor(null);
      return;
    }
    const chosen = files.filter((f) => selected.ids.includes(f.id));
    const ends = Object.fromEntries(chosen.map((f) => [f.id, textOf(f, field).length]));
    setCursor({ field, focus: src.id, at: ends, from: { ...ends }, tick: 0 });
  };

  /** What a box shows: while several are being typed in, the name each would get; otherwise what was typed
   *  (an empty box shows the source's name greyed out). */
  const shownText = (f: Source, field: "name" | "title") => {
    const planned = renamed.get(f.id);
    if (planned !== undefined && (renameField === field || linked.has(rename?.layout ?? ""))) return field === "name" ? cleanName(planned) : planned;
    return cursor?.field === field && multi(f.id) ? textOf(f, field) : field === "name" ? (f.outName ?? "") : (f.outTitle ?? "");
  };

  /** An input method finished a word in the box with focus: put the same word in at every other cursor. */
  const compositionEnd = (e: React.CompositionEvent<HTMLInputElement>, files: Source[], src: Source, field: "name" | "title", isLinked: boolean) => {
    const started = composing.current;
    composing.current = null;
    if (!started || !cursor || cursor.field !== field || !multi(src.id)) return;
    const final = e.currentTarget.value;
    composed.current = final;
    const { before, start, end } = started;
    const tail = before.length - end;
    const word = final.startsWith(before.slice(0, start)) && final.endsWith(before.slice(end)) ? final.slice(start, final.length - tail) : e.data;
    atEveryCursor(files, field, isLinked, (t, sel, focused) => (focused ? [final, start + word.length] : replace(t, sel, word)));
  };

  /** One edit at every cursor: ``fn`` turns a box's text and selection into a new text, cursor and
   *  selection start (the cursor's place again when it leaves nothing selected). */
  const atEveryCursor = (
    files: Source[],
    field: "name" | "title",
    isLinked: boolean,
    fn: (text: string, sel: Sel, focused: boolean) => [string, number, number?],
  ) => {
    if (!cursor) return;
    const at: Record<string, number> = { ...cursor.at };
    const from: Record<string, number> = { ...cursor.from };
    for (const f of files.filter((x) => selected.ids.includes(x.id))) {
      const before = textOf(f, field);
      const head = Math.min(cursor.at[f.id] ?? before.length, before.length);
      const anchor = Math.min(cursor.from[f.id] ?? head, before.length);
      const sel = { head, anchor, start: Math.min(head, anchor), end: Math.max(head, anchor) };
      const [text, pos, keep] = fn(before, sel, f.id === cursor.focus);
      at[f.id] = Math.max(0, Math.min(pos, text.length));
      from[f.id] = Math.max(0, Math.min(keep ?? pos, text.length));
      if (text !== before)
        onNames([f.id], () =>
          field === "name"
            ? isLinked ? { outName: text, outTitle: text } : { outName: text }
            : isLinked ? { outTitle: text, outName: cleanName(text) } : { outTitle: text },
        );
    }
    setCursor({ ...cursor, at, from, tick: cursor.tick + 1 });
  };

  /** Keys while several boxes are being typed in: each acts at each box's own cursor. */
  const multiKey = (e: React.KeyboardEvent<HTMLInputElement>, files: Source[], src: Source, field: "name" | "title", isLinked: boolean) => {
    if (!cursor || cursor.field !== field || !multi(src.id)) return;
    // An input method composing a word handles its own keys.
    if (e.nativeEvent.isComposing || e.key === "Process") return;
    const k = e.key;
    const word = e.ctrlKey || e.metaKey; // Ctrl+arrows and Ctrl+Backspace work a word at a time
    const shift = e.shiftKey; // Shift+arrows, Home and End select
    // AltGr (Ctrl+Alt on Windows) types characters such as @ and € on many keyboards.
    const char = k.length === 1 && (!(e.ctrlKey || e.metaKey || e.altKey) || e.getModifierState("AltGraph"));
    let fn: ((text: string, sel: Sel) => [string, number, number?]) | null = null;
    // Moving the cursor to ``to``: with Shift the selection grows from where it started.
    const move = (t: string, sel: Sel, to: number): [string, number, number] => [t, to, shift ? sel.anchor : to];
    // Left and Right without Shift first close a selection, at its start or end.
    const collapse = (sel: Sel) => !shift && sel.start !== sel.end;
    if (word && !e.altKey && k.toLowerCase() === "a") fn = (t) => [t, t.length, 0];
    else if (k === "ArrowLeft") fn = (t, sel) => move(t, sel, collapse(sel) ? sel.start : word ? wordStart(t, sel.head) : sel.head - 1);
    else if (k === "ArrowRight") fn = (t, sel) => move(t, sel, collapse(sel) ? sel.end : word ? wordEnd(t, sel.head) : sel.head + 1);
    else if (k === "Home") fn = (t, sel) => move(t, sel, 0);
    else if (k === "End") fn = (t, sel) => move(t, sel, t.length);
    else if (k === "Backspace")
      fn = (t, sel) => (sel.start !== sel.end ? replace(t, sel, "") : replace(t, { ...sel, start: word ? wordStart(t, sel.head) : Math.max(0, sel.head - 1) }, ""));
    else if (k === "Delete")
      fn = (t, sel) => (sel.start !== sel.end ? replace(t, sel, "") : replace(t, { ...sel, end: word ? wordEnd(t, sel.head) : Math.min(t.length, sel.head + 1) }, ""));
    else if (char) fn = (t, sel) => replace(t, sel, k);
    if (k === "Escape") {
      e.currentTarget.blur();
      return;
    }
    if (!fn) return;
    e.preventDefault();
    atEveryCursor(files, field, isLinked, fn);
  };

  /** Cutting while several boxes are being typed in: the clipboard gets the focused box's selection, and the
   *  selection is removed from every box. */
  const multiCut = (e: React.ClipboardEvent<HTMLInputElement>, files: Source[], src: Source, field: "name" | "title", isLinked: boolean) => {
    if (!cursor || cursor.field !== field || !multi(src.id)) return;
    const el = e.currentTarget;
    e.preventDefault();
    e.clipboardData.setData("text/plain", el.value.slice(el.selectionStart ?? 0, el.selectionEnd ?? 0));
    atEveryCursor(files, field, isLinked, (t, sel) => replace(t, sel, ""));
  };

  /** Pasting while several boxes are being typed in: the text goes in at every cursor. */
  const multiPaste = (e: React.ClipboardEvent<HTMLInputElement>, files: Source[], src: Source, field: "name" | "title", isLinked: boolean) => {
    if (!cursor || cursor.field !== field || !multi(src.id)) return;
    e.preventDefault();
    const text = e.clipboardData.getData("text").replace(/[\r\n]+/g, " ");
    atEveryCursor(files, field, isLinked, (t, sel) => replace(t, sel, text));
  };

  /** Clicking inside the box with focus moves every cursor to that place (or the end of a shorter name), and
   *  dragging (or double-clicking a word) there selects the same characters in every box. */
  const multiClick = (e: React.MouseEvent<HTMLInputElement>, files: Source[], src: Source, field: "name" | "title") => {
    if (!cursor || cursor.field !== field || cursor.focus !== src.id) return;
    const el = e.currentTarget;
    const [a, b] = [el.selectionStart ?? 0, el.selectionEnd ?? 0];
    const [anchor, head] = el.selectionDirection === "backward" ? [b, a] : [a, b];
    const chosen = files.filter((f) => selected.ids.includes(f.id));
    const clamp = (f: Source, n: number) => Math.min(n, textOf(f, field).length);
    setCursor({
      ...cursor,
      tick: cursor.tick + 1,
      at: Object.fromEntries(chosen.map((f) => [f.id, clamp(f, head)])),
      from: Object.fromEntries(chosen.map((f) => [f.id, clamp(f, anchor)])),
    });
  };

  const files = project.sources.filter((src) => src.group === group);
  const layouts = project.layouts
    .map((l) => ({ ...l, files: files.filter((f) => f.layout === l.id) }))
    .filter((l) => l.files.length > 0)
    // Numbered before hiding, so a layout keeps its number when others are hidden.
    .map((l, i) => ({ ...l, number: i + 1 }));
  // Unticked files are left out of the episode lists, and a layout whose files are all unticked is hidden,
  // until one is ticked again. The name buttons work on the files shown.
  const shown = layouts
    .map((l) => ({ ...l, total: l.files.length, files: l.files.filter((f) => f.ticked) }))
    .filter((l) => l.files.length > 0);
  const hidden = layouts.length - shown.length;

  // What the rename bar would give each file of its layout: the selected ones, or else all those shown.
  const renameTargets = (layoutFiles: Source[]) => {
    const chosen = layoutFiles.filter((f) => selected.ids.includes(f.id));
    return chosen.length ? chosen : layoutFiles;
  };
  const renamed = new Map<string, string>();
  const renameLayout = rename ? shown.find((l) => l.id === rename.layout) : undefined;
  if (rename && renameLayout) {
    const lines = rename.list.split(/\r?\n/).map((l) => l.trim());
    renameTargets(renameLayout.files).forEach((f, i) => {
      let text: string | undefined;
      if (rename.mode === "pattern") text = rename.pattern ? expand(rename.pattern, { name: f.name, title: f.outTitle || f.title || "" }, i, rename.start) : undefined;
      else if (rename.mode === "list") text = lines[i] || undefined;
      else text = lookedUp(rename.lookup, f, i);
      if (text !== undefined) renamed.set(f.id, text);
    });
  }
  const applyRename = () => {
    if (!rename) return;
    const isLinked = linked.has(rename.layout);
    const plan = new Map(renamed);
    const field = rename.mode === "lookup" ? "title" : rename.field;
    onNames([...plan.keys()], (f) => {
      const text = plan.get(f.id) ?? "";
      if (field === "name") return isLinked ? { outName: cleanName(text), outTitle: text } : { outName: cleanName(text) };
      return isLinked ? { outTitle: text, outName: cleanName(text) } : { outTitle: text };
    });
    lastRename.current = { field: rename.field, mode: rename.mode, pattern: rename.pattern, list: rename.list, start: rename.start, lookup: rename.lookup };
    setRename(null);
  };

  // Title lookup: find the show, then fetch the episode titles of the seasons the files need.
  const setLookup = (patch: Partial<Lookup>) => setRename((r) => (r ? { ...r, lookup: { ...r.lookup, ...patch } } : r));
  const searchShows = async () => {
    if (!rename) return;
    setLookup({ busy: true, error: "", shows: [], show: "", episodes: [] });
    try {
      const r = await api.titleSearch(rename.lookup.query);
      setLookup({ busy: false, shows: r.shows, show: r.shows[0]?.id ?? "", error: r.shows.length ? "" : "No show of that name was found." });
    } catch (e) {
      setLookup({ busy: false, error: (e as Error).message });
    }
  };
  const lookupFiles = renameLayout && rename?.mode === "lookup" ? renameTargets(renameLayout.files) : [];
  const neededSeasons = rename
    ? [...new Set(rename.lookup.match === "names" ? lookupFiles.map((f) => episodeOf(f.outName || f.name).season ?? rename.lookup.season) : [rename.lookup.season])].sort((a, b) => a - b)
    : [];
  const episodesKey = rename?.mode === "lookup" && rename.lookup.show ? `${rename.lookup.show}|${neededSeasons.join(",")}` : "";
  useEffect(() => {
    if (!episodesKey) return;
    const [show, seasons] = episodesKey.split("|");
    let stale = false;
    setLookup({ busy: true, error: "" });
    api
      .titleEpisodes(show, seasons ? seasons.split(",").map(Number) : [])
      .then((r) => !stale && setLookup({ busy: false, episodes: r.episodes, error: r.episodes.length ? "" : "That show has no episodes listed for that season." }))
      .catch((e: Error) => !stale && setLookup({ busy: false, episodes: [], error: e.message }));
    return () => {
      stale = true;
    };
  }, [episodesKey]);

  const describe = (tracks: Track[]) => {
    const audio = tracks.filter((t) => t.kind === "Audio").length;
    const subs = tracks.filter((t) => t.kind === "Subtitles").length;
    return `${audio} audio · ${subs} subtitle${subs === 1 ? "" : "s"}`;
  };

  return (
    <div
      className="editor"
      // A click on empty space (not on an episode row or a control) clears the episode selection.
      onMouseDown={(e) => {
        const t = e.target as HTMLElement;
        if (selected.ids.length && !t.closest(".episodes-table tbody tr, button, input, textarea, .select, [role=checkbox]"))
          setSelected({ ids: [], anchor: "" });
      }}
    >
      <div className="bar">
        <div className="bar-title">
          <Eyebrow>TRACKS & NAMES</Eyebrow>
          <h2>
            {files.length} file{files.length === 1 ? "" : "s"} in {layouts.length} layout{layouts.length === 1 ? "" : "s"}
            {project.groups.length > 1 && ` · group ${group}`}
          </h2>
          {hidden > 0 && (
            <span className="muted">
              {hidden} layout{hidden === 1 ? "" : "s"} hidden: {hidden === 1 ? "its files are" : "their files are"} all unticked
            </span>
          )}
        </div>
      </div>
      <div className="editor-body">
        {off && (off.tracks || off.names) && (
          <div className="msg msg-warn banner">
            <CircleAlert size={14} />
            <span>
              {off.part
                ? "Tracks & names is switched off in the recipe, so nothing set here is used: every track is kept and outputs keep the source's names and titles. Turn the part on in the recipe to use them."
                : off.names
                  ? "The Episode names card is switched off in the recipe, so the output names and titles typed here are not used. Turn it on to use them."
                  : "The Audio & subtitles card is switched off in the recipe, so every track is kept, whatever is unticked here. Turn it on to use the ticks."}
            </span>
          </div>
        )}
        <Banner text="These are the tracks in your files, in the order the outputs get them. Untick a track, the fonts or the chapters to leave them out; drag a track (or use its arrows) to move it; change its name or language; and choose which audio and subtitle track players pick first (Default) and which subtitles always show (Forced). Changes apply to every file in that layout in this group. Output names and titles are changed in the episode lists; an empty box keeps the source's." />
        {shown.length === 0 && layouts.length > 0 && (
          <p className="muted">Every file is unticked. Tick a file in Sources to see its tracks and names.</p>
        )}
        {shown.map((layout) => (
          <section key={layout.id} className="layout-block">
            <div className="layout-head">
              <Eyebrow>LAYOUT {layout.number}</Eyebrow>
              <span className="muted">
                {layout.files.length === layout.total
                  ? `${layout.files.length} file${layout.files.length === 1 ? "" : "s"}`
                  : `${layout.files.length} of ${layout.total} files ticked`}{" "}
                · {describe(layout.tracks)}
              </span>
            </div>
            <div className="tracks-grid">
              <TrackTable
                found={layout.tracks}
                start={layout.start ?? []}
                arrangement={layout.files[0]?.tracks ?? []}
                languages={languages}
                onChange={(next) => onTracks(layout.id, next)}
              />
              <section
                className="surface episodes-box"
                onKeyDown={(e) => {
                  if (e.key === "Escape" && !(e.target instanceof HTMLInputElement)) setSelected({ ids: [], anchor: "" });
                  if (e.key === "F2" && e.shiftKey) {
                    e.preventDefault();
                    setRename({ layout: layout.id, ...lastRename.current });
                  } else if (e.key === "F2") {
                    // Into the first selected episode's name box; with several selected, typing goes into all.
                    e.preventDefault();
                    const first = layout.files.find((f) => selected.ids.includes(f.id)) ?? layout.files[0];
                    document.querySelector<HTMLInputElement>(`[data-name-for="${first?.id}"]`)?.focus();
                  } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a" && !(e.target instanceof HTMLInputElement)) {
                    e.preventDefault();
                    setSelected({ ids: layout.files.map((f) => f.id), anchor: layout.files[0]?.id ?? "" });
                  }
                }}
              >
                <div className="surface-head row">
                  <Eyebrow small>EPISODES</Eyebrow>
                  <span className="grow" />
                  <button
                    className={rename?.layout === layout.id ? "btn small on" : "btn small"}
                    aria-pressed={rename?.layout === layout.id}
                    title="Rename the selected episodes (or all of them) with a pattern such as Show S01E## or a pasted list (Shift+F2)"
                    onClick={() => setRename(rename?.layout === layout.id ? null : { layout: layout.id, ...lastRename.current })}
                  >
                    <ListOrdered size={13} /> Rename…
                  </button>
                  <button
                    className={rename?.layout === layout.id && rename.mode === "lookup" ? "btn small on" : "btn small"}
                    title={
                      titleService === "none"
                        ? "Fetch episode titles from TVMaze or TMDB. Turn title lookup on in Settings > Tracks & names first."
                        : `Fetch the episodes' titles from ${titleService === "tmdb" ? "TMDB" : "TVMaze"}`
                    }
                    onClick={() => {
                      if (titleService === "none") {
                        push("info", "Title lookup is off", "Choose TVMaze or TMDB in Settings > Tracks & names to fetch episode titles. Nothing is sent anywhere until you do.");
                        return;
                      }
                      if (rename?.layout === layout.id && rename.mode === "lookup") return setRename(null);
                      const first = layout.files[0];
                      const lookup = lastRename.current.lookup.query
                        ? lastRename.current.lookup
                        : { ...LOOKUP_START, query: first ? showGuess({ name: first.name, title: first.title ?? "" }) : "", season: episodeOf(first?.name ?? "").season ?? 1 };
                      setRename({ layout: layout.id, ...lastRename.current, mode: "lookup", lookup });
                    }}
                  >
                    <Search size={13} /> Look up titles…
                  </button>
                  <button
                    className={linked.has(layout.id) ? "btn small on" : "btn small"}
                    aria-pressed={linked.has(layout.id)}
                    title={linked.has(layout.id) ? "Names and titles are linked: typing in one fills both. Click to unlink" : "Link names and titles: typing in one fills both"}
                    onClick={() => toggleLink(layout.id, layout.files)}
                  >
                    {linked.has(layout.id) ? <Link2 size={13} /> : <Unlink2 size={13} />} {linked.has(layout.id) ? "Linked" : "Link"}
                  </button>
                  <button
                    className="btn small"
                    title="Name each output after the file's title"
                    disabled={!layout.files.some((f) => f.title)}
                    onClick={() => onNames(layout.files.map((f) => f.id), (f) => (f.title ? { outName: cleanName(f.outTitle || f.title) } : {}))}
                  >
                    Names from titles
                  </button>
                  <button
                    className="btn small"
                    title="Set each output's title to its file name"
                    onClick={() => onNames(layout.files.map((f) => f.id), (f) => ({ outTitle: f.outName || stem(f.name) }))}
                  >
                    Titles from names
                  </button>
                  <button
                    className="btn small"
                    title="Back to the source's names and titles"
                    onClick={() => onNames(layout.files.map((f) => f.id), () => ({ outName: undefined, outTitle: undefined }))}
                  >
                    Reset
                  </button>
                </div>
                {rename?.layout === layout.id && (
                  <RenameBar
                    state={rename}
                    count={renameTargets(layout.files).length}
                    selectedCount={layout.files.filter((f) => selected.ids.includes(f.id)).length}
                    linked={linked.has(layout.id)}
                    same={renamed.size > 1 && new Set([...renamed.values()].map((t) => cleanName(t).toLowerCase())).size < renamed.size}
                    onChange={(patch) => setRename({ ...rename, ...patch })}
                    onLookup={setLookup}
                    onSearch={searchShows}
                    guess={layout.files[0] ? showGuess({ name: layout.files[0].name, title: layout.files[0].title ?? "" }) : ""}
                    seasonGuess={episodeOf(layout.files[0]?.name ?? "").season ?? 1}
                    onApply={applyRename}
                    onCancel={() => setRename(null)}
                  />
                )}
                <div className="table-scroll">
                <table className="table episodes-table">
                  <thead>
                    <tr>
                      <th>File</th>
                      <th>Output name</th>
                      <th>Title</th>
                    </tr>
                  </thead>
                  <tbody>
                    {layout.files.map((src) => (
                      <tr key={src.id} className={selected.ids.includes(src.id) ? "sel" : undefined}>
                        <td
                          className="muted file-cell"
                          title="Click to select; Ctrl or Shift to select several. Then typing in one of their boxes types in all of them (F2 jumps to the name)"
                          onPointerDown={(e) => {
                            if (e.button === 0 && !e.shiftKey && !e.ctrlKey && !e.metaKey) drag.current = { start: src.id, moved: false };
                          }}
                          onPointerEnter={(e) => {
                            if (!drag.current || !(e.buttons & 1)) return;
                            const ids = layout.files.map((f) => f.id);
                            if (!ids.includes(drag.current.start)) return;
                            drag.current.moved = true;
                            const [a, b] = [ids.indexOf(drag.current.start), ids.indexOf(src.id)].sort((x, y) => x - y);
                            setSelected({ ids: ids.slice(a, b + 1), anchor: drag.current.start });
                          }}
                          onClick={(e) => {
                            if (drag.current?.moved) return;
                            pick(layout.files, src.id, e);
                          }}
                        >
                          {src.name}
                        </td>
                        <td>
                          <span className="name-cell">
                            <span className="caret-host">
                              <input
                                ref={(el) => {
                                  boxes.current[`name:${src.id}`] = el;
                                }}
                                className={["input cell-input", mirroring === "name" && multi(src.id) ? "mirroring" : "", renamed.has(src.id) && (renameField === "name" || linked.has(layout.id)) ? "previewing" : ""].join(" ").trim()}
                                data-name-for={src.id}
                                value={shownText(src, "name")}
                                placeholder={stem(src.name)}
                                aria-label={`Output name for ${src.name}`}
                                onFocus={() => enter(layout.files, src, "name")}
                                onCompositionStart={(e) => (composing.current = { before: e.currentTarget.value, start: e.currentTarget.selectionStart ?? 0, end: e.currentTarget.selectionEnd ?? 0 })}
                                onCompositionEnd={(e) => compositionEnd(e, layout.files, src, "name", linked.has(layout.id))}
                                onBlur={() => setCursor(null)}
                                onKeyDown={(e) => multiKey(e, layout.files, src, "name", linked.has(layout.id))}
                                onPaste={(e) => multiPaste(e, layout.files, src, "name", linked.has(layout.id))}
                                onCut={(e) => multiCut(e, layout.files, src, "name", linked.has(layout.id))}
                                onMouseUp={(e) => multiClick(e, layout.files, src, "name")}
                                onChange={(e) => type(layout.files, src, "name", e.target.value, linked.has(layout.id))}
                              />
                              {cursor?.field === "name" && multi(src.id) && (
                                <FakeCaret key={cursor.tick} input={boxes.current[`name:${src.id}`]} value={shownText(src, "name")} index={cursor.at[src.id] ?? 0} from={cursor.from[src.id]} />
                              )}
                            </span>
                            <span className="muted">.{ext}</span>
                          </span>
                        </td>
                        <td>
                          <span className="caret-host wide">
                            <input
                              ref={(el) => {
                                boxes.current[`title:${src.id}`] = el;
                              }}
                              className={["input cell-input wide", mirroring === "title" && multi(src.id) ? "mirroring" : "", renamed.has(src.id) && (renameField === "title" || linked.has(layout.id)) ? "previewing" : ""].join(" ").trim()}
                              value={shownText(src, "title")}
                              placeholder={src.title || "No title"}
                              aria-label={`Title for ${src.name}`}
                              onFocus={() => enter(layout.files, src, "title")}
                              onCompositionStart={(e) => (composing.current = { before: e.currentTarget.value, start: e.currentTarget.selectionStart ?? 0, end: e.currentTarget.selectionEnd ?? 0 })}
                              onCompositionEnd={(e) => compositionEnd(e, layout.files, src, "title", linked.has(layout.id))}
                              onBlur={() => setCursor(null)}
                              onKeyDown={(e) => multiKey(e, layout.files, src, "title", linked.has(layout.id))}
                              onPaste={(e) => multiPaste(e, layout.files, src, "title", linked.has(layout.id))}
                                onCut={(e) => multiCut(e, layout.files, src, "title", linked.has(layout.id))}
                              onMouseUp={(e) => multiClick(e, layout.files, src, "title")}
                              onChange={(e) => type(layout.files, src, "title", e.target.value, linked.has(layout.id))}
                            />
                            {cursor?.field === "title" && multi(src.id) && (
                              <FakeCaret key={cursor.tick} input={boxes.current[`title:${src.id}`]} value={shownText(src, "title")} index={cursor.at[src.id] ?? 0} from={cursor.from[src.id]} />
                            )}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                </div>
              </section>
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}

interface RenameState {
  layout: string;
  /** Which boxes it fills (with names and titles linked, both). Titles looked up always go into titles. */
  field: "name" | "title";
  /** A pattern (Show S01E##), a pasted list with one line per episode, or titles looked up online. */
  mode: "pattern" | "list" | "lookup";
  pattern: string;
  list: string;
  /** The first number a run of # gives. */
  start: number;
  lookup: Lookup;
}

/** Looking up episode titles: the show searched for and picked, and how files are matched to episodes. */
interface Lookup {
  query: string;
  shows: TitleShow[];
  show: string;
  /** The season for files whose names carry none (or for matching in list order). */
  season: number;
  /** "names": by the episode numbers in the file names (or typed output names); "order": in list order. */
  match: "names" | "order";
  /** In list order: the episode the first file is. */
  from: number;
  episodes: TitleEpisode[];
  busy: boolean;
  error: string;
}

const LOOKUP_START: Lookup = { query: "", shows: [], show: "", season: 1, match: "names", from: 1, episodes: [], busy: false, error: "" };

/** The title looked up for the file at ``index`` of those being renamed, if one was found. */
function lookedUp(l: Lookup, f: Source, index: number): string | undefined {
  let season = l.season;
  let number: number;
  if (l.match === "names") {
    const found = episodeOf(f.outName || f.name);
    if (found.episode === undefined) return undefined;
    number = found.episode;
    season = found.season ?? l.season;
  } else number = l.from + index;
  return l.episodes.find((e) => e.season === season && e.episode === number)?.title || undefined;
}

/** The rename bar above an episode list. The boxes below show what each file would get. */
function RenameBar({
  state,
  count,
  selectedCount,
  linked,
  same,
  onChange,
  onLookup,
  onSearch,
  guess,
  seasonGuess,
  onApply,
  onCancel,
}: {
  onLookup: (patch: Partial<Lookup>) => void;
  onSearch: () => void;
  /** The show's name guessed from the first file, and its season. */
  guess: string;
  seasonGuess: number;
  state: RenameState;
  count: number;
  selectedCount: number;
  linked: boolean;
  /** Two files would get the same name. */
  same: boolean;
  onChange: (patch: Partial<RenameState>) => void;
  onApply: () => void;
  onCancel: () => void;
}) {
  const keys = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      onCancel();
    } else if (e.key === "Enter" && state.mode === "lookup" && !(e.ctrlKey || e.metaKey) && e.target instanceof HTMLInputElement && e.target.name === "show") {
      e.preventDefault();
      onSearch();
    } else if (e.key === "Enter" && (state.mode === "pattern" || state.mode === "lookup" || e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      onApply();
    }
  };
  const lines = state.list.split(/\r?\n/).filter((l) => l.trim()).length;
  const what = linked ? "names and titles" : state.mode === "lookup" || state.field === "title" ? "titles" : "names";
  const l = state.lookup;
  return (
    <div className="rename-bar" onKeyDown={keys}>
      <div className="row rename-row">
        <Segmented<"pattern" | "list" | "lookup">
          value={state.mode}
          onChange={(mode) =>
            onChange(mode === "lookup" && !l.query ? { mode, lookup: { ...l, query: guess, season: seasonGuess } } : { mode })
          }
          options={[
            { value: "pattern", label: "Pattern" },
            { value: "list", label: "List" },
            { value: "lookup", label: "Look up titles" },
          ]}
        />
        {!linked && state.mode !== "lookup" && (
          <Segmented<"name" | "title">
            value={state.field}
            onChange={(field) => onChange({ field })}
            options={[
              { value: "name", label: "Names" },
              { value: "title", label: "Titles" },
            ]}
          />
        )}
        {state.mode === "pattern" && (
          <>
            <input
              className="input grow"
              autoFocus
              value={state.pattern}
              placeholder="Jujutsu Kaisen S02E##"
              aria-label="Rename pattern"
              spellCheck={false}
              onChange={(e) => onChange({ pattern: e.target.value })}
            />
            <label className="row rename-start" title="The number the first episode gets from a run of #">
              Start at
              <input
                className="input"
                type="number"
                min={0}
                value={state.start}
                aria-label="Start at"
                onChange={(e) => onChange({ start: Math.max(0, Math.floor(Number(e.target.value) || 0)) })}
              />
            </label>
          </>
        )}
        {state.mode === "lookup" && (
          <>
            <input
              className="input grow"
              name="show"
              autoFocus
              value={l.query}
              placeholder="The show's name"
              aria-label="Show to look up"
              spellCheck={false}
              onChange={(e) => onLookup({ query: e.target.value })}
            />
            <button className="btn small" onClick={onSearch} disabled={!l.query.trim() || l.busy}>
              Search
            </button>
          </>
        )}
        <span className="grow" />
        <button
          className="btn small primary"
          onClick={onApply}
          disabled={state.mode === "pattern" ? !state.pattern : state.mode === "list" ? !lines : !l.episodes.length}
        >
          Rename {count} {what}
        </button>
        <button className="btn small" onClick={onCancel}>
          Cancel
        </button>
      </div>
      {state.mode === "lookup" && l.shows.length > 0 && (
        <div className="row rename-row">
          <Select
            value={l.show}
            options={l.shows.map((sh) => ({ value: sh.id, label: sh.year ? `${sh.name} (${sh.year})` : sh.name }))}
            onChange={(show) => onLookup({ show })}
            label="Show"
          />
          <label className="row rename-start" title="The season of files whose names carry none">
            Season
            <input
              className="input"
              type="number"
              min={0}
              value={l.season}
              aria-label="Season"
              onChange={(e) => onLookup({ season: Math.max(0, Math.floor(Number(e.target.value) || 0)) })}
            />
          </label>
          <Segmented<"names" | "order">
            value={l.match}
            onChange={(match) => onLookup({ match })}
            options={[
              { value: "names", label: "By episode numbers in the names" },
              { value: "order", label: "In list order" },
            ]}
          />
          {l.match === "order" && (
            <label className="row rename-start" title="The episode the first file is">
              From episode
              <input
                className="input"
                type="number"
                min={0}
                value={l.from}
                aria-label="From episode"
                onChange={(e) => onLookup({ from: Math.max(0, Math.floor(Number(e.target.value) || 0)) })}
              />
            </label>
          )}
          {l.busy && <span className="muted small">Looking up…</span>}
        </div>
      )}
      {state.mode === "lookup" && l.error && (
        <div className="msg msg-warn">
          <CircleAlert size={14} />
          <span>{l.error}</span>
        </div>
      )}
      {state.mode === "list" && (
        <textarea
          className="input rename-list"
          autoFocus
          rows={Math.min(10, Math.max(3, count))}
          value={state.list}
          placeholder={"One per line, in list order:\nRyomen Sukuna\nFor Myself\nGirl of Steel"}
          aria-label="Names, one per line"
          spellCheck={false}
          onChange={(e) => onChange({ list: e.target.value })}
        />
      )}
      <p className="muted small rename-help">
        {selectedCount ? `The ${count} selected episode${count === 1 ? "" : "s"}` : `All ${count} episode${count === 1 ? "" : "s"} (select some to rename only those)`},{" "}
        in list order.{" "}
        {state.mode === "lookup" ? (
          <>
            Titles come from the service chosen in Settings &gt; Tracks &amp; names (only the show&apos;s name typed here is sent). Each file gets the title of its episode: by the
            season and episode numbers in its name (or the output name typed for it), or counting in list order. Enter renames, Esc cancels.
          </>
        ) : state.mode === "pattern" ? (
          <>
            <code>##</code> counts up from the start number, padded to its length (01, 02…); <code>{"{name}"}</code> is the source&apos;s name, <code>{"{title}"}</code> the title (typed, or else the source&apos;s);{" "}
            <code>{"{season}"}</code> and <code>{"{episode}"}</code> are the numbers in its file name; <code>\#</code> is a plain #. Enter renames, Esc cancels.
          </>
        ) : (
          <>
            Line 1 goes to the first episode, line 2 to the second, and so on{lines && lines !== count ? ` (${lines} line${lines === 1 ? "" : "s"} for ${count} episodes: the rest keep theirs)` : ""}. Ctrl+Enter renames.
          </>
        )}
      </p>
      {same && (state.field === "name" || linked) && (
        <div className="msg msg-warn">
          <CircleAlert size={14} />
          <span>Some files would get the same name. Add ## or a placeholder, or Start would refuse them.</span>
        </div>
      )}
    </div>
  );
}

/**
 * A layout's tracks in output order: kept or not, moved by dragging or with the arrows (within their kind:
 * audio stays before subtitles), renamed, given a language, and marked default or forced.
 */
function TrackTable({
  found,
  start,
  arrangement,
  languages,
  onChange,
}: {
  /** The tracks as the source has them. */
  found: Track[];
  /** Where these files start, and Reset goes back to. */
  start: TrackChoice[];
  /** How this layout's files arrange them. */
  arrangement: TrackChoice[];
  languages: { code: string; name: string }[];
  onChange: (next: TrackChoice[]) => void;
}) {
  const [dragging, setDragging] = useState<string | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const byId = new Map(found.map((t) => [t.id, t]));
  const rows = arrangement.filter((c) => byId.has(c.id));
  const kindOf = (id: string) => byId.get(id)?.kind ?? "";
  const set = (id: string, patch: Partial<TrackChoice>) => onChange(rows.map((c) => (c.id === id ? { ...c, ...patch } : c)));
  /** Default is one track of a kind, or none: marking one unmarks the others. */
  const setDefault = (id: string, on: boolean) =>
    onChange(rows.map((c) => (c.id === id ? { ...c, default: on } : on && kindOf(c.id) === kindOf(id) ? { ...c, default: false } : c)));
  /** Move ``id`` to where ``target`` is, within its kind. */
  const moveTo = (id: string, target: string) => {
    if (id === target || kindOf(id) !== kindOf(target)) return;
    const next = rows.filter((c) => c.id !== id);
    const from = rows.findIndex((c) => c.id === id);
    const to = rows.findIndex((c) => c.id === target);
    next.splice(next.findIndex((c) => c.id === target) + (from < to ? 1 : 0), 0, rows[from]);
    onChange(next);
  };
  const step = (id: string, by: -1 | 1) => {
    const same = rows.filter((c) => kindOf(c.id) === kindOf(id));
    const i = same.findIndex((c) => c.id === id);
    const target = same[i + by];
    if (target) moveTo(id, target.id);
  };
  const reset = () => onChange(start.map((c) => ({ ...c })));
  const languageOptions = (code: string) => {
    const list = languages.some((l) => l.code === code) ? languages : [...languages, { code, name: code }];
    return list.map((l) => ({ value: l.code, label: l.code === "und" ? l.name : `${l.name} (${l.code})` }));
  };

  return (
    <section className="surface tracks-box">
      <div className="surface-head row">
        <Eyebrow small>TRACKS</Eyebrow>
        <span className="grow" />
        <button className="btn small" title="Back to where these files started: every track kept in the source's order, with its names and languages; the first audio and subtitle track default, none forced" onClick={reset}>
          <RotateCcw size={13} /> Reset
        </button>
      </div>
      <div className="table-scroll">
        <table className="table track-table">
          <thead>
            <tr>
              <th aria-label="Move" />
              <th>Keep</th>
              <th>Track</th>
              <th>Language</th>
              <th>Name</th>
              <th title="The track players pick first">Default</th>
              <th title="Subtitles shown even when subtitles are off (signs, songs, foreign lines)">Forced</th>
            </tr>
          </thead>
          <tbody
            // Leaving the list, not just moving between the parts of a row, takes the line away (rows have
            // many parts, and leaving each one would make the line flicker).
            onDragLeave={(e) => {
              if (!(e.relatedTarget instanceof Node) || !e.currentTarget.contains(e.relatedTarget)) setOver(null);
            }}
          >
            {rows.map((c, i) => {
              const t = byId.get(c.id)!;
              const media = t.kind === "Audio" || t.kind === "Subtitles";
              const same = rows.filter((x) => kindOf(x.id) === t.kind);
              const place = same.findIndex((x) => x.id === c.id);
              const section = (k: string) => (k === "Audio" ? "AUDIO" : k === "Subtitles" ? "SUBTITLES" : "FONTS & CHAPTERS");
              const prev = i > 0 ? byId.get(rows[i - 1].id)?.kind : undefined;
              const heading = i === 0 || section(prev ?? "") !== section(t.kind);
              return (
                <Fragment key={c.id}>
                {heading && (
                  <tr className="track-section">
                    <td colSpan={7}>
                      <Eyebrow small>{section(t.kind)}</Eyebrow>
                    </td>
                  </tr>
                )}
                <tr
                  className={[c.keep ? "" : "off", dragging === c.id ? "dragging" : "", over === c.id && dragging && kindOf(dragging) === t.kind ? "drop-target" : ""].join(" ").trim() || undefined}
                  onDragOver={(e) => {
                    if (!dragging || kindOf(dragging) !== t.kind) return;
                    e.preventDefault();
                    setOver(c.id);
                  }}
                  onDrop={(e) => {
                    e.preventDefault();
                    if (dragging) moveTo(dragging, c.id);
                    setDragging(null);
                    setOver(null);
                  }}
                >
                  <td className="move-cell">
                    {media && same.length > 1 && (
                      <span className="row move">
                        <span
                          className="grip"
                          draggable
                          title="Drag to move"
                          onDragStart={(e) => {
                            e.dataTransfer.effectAllowed = "move";
                            e.dataTransfer.setData("text/plain", c.id);
                            setDragging(c.id);
                          }}
                          onDragEnd={() => {
                            setDragging(null);
                            setOver(null);
                          }}
                        >
                          <GripVertical size={13} />
                        </span>
                        <button className="icon-btn tiny" aria-label={`Move ${t.kind} ${t.n} up`} disabled={place === 0} onClick={() => step(c.id, -1)}>
                          <ChevronUp size={12} />
                        </button>
                        <button className="icon-btn tiny" aria-label={`Move ${t.kind} ${t.n} down`} disabled={place === same.length - 1} onClick={() => step(c.id, 1)}>
                          <ChevronDown size={12} />
                        </button>
                      </span>
                    )}
                  </td>
                  <td>
                    <Checkbox on={c.keep} onChange={(on) => set(c.id, { keep: on })} label={`Keep ${t.kind} ${t.n || ""}`.trim()} />
                  </td>
                  <td>
                    <div className="track-cell">
                      <span>{t.n ? `${t.kind} ${t.n}` : t.kind}</span>
                      <span className="muted small">{media ? t.fmt : t.name}</span>
                    </div>
                  </td>
                  <td>
                    {media && (
                      <Select
                        value={c.lang ?? t.code}
                        options={languageOptions(c.lang ?? t.code)}
                        onChange={(lang) => set(c.id, { lang })}
                        label={`Language of ${t.kind} ${t.n}`}
                      />
                    )}
                  </td>
                  <td className="name-col">
                    {media && (
                      <input
                        className="input cell-input wide"
                        value={c.name ?? ""}
                        placeholder="No name"
                        aria-label={`Name of ${t.kind} ${t.n}`}
                        onChange={(e) => set(c.id, { name: e.target.value })}
                      />
                    )}
                  </td>
                  <td>
                    {media && <Checkbox on={!!c.default} disabled={!c.keep} onChange={(on) => setDefault(c.id, on)} label={`${t.kind} ${t.n} is the default`} />}
                  </td>
                  <td>
                    {t.kind === "Subtitles" && <Checkbox on={!!c.forced} disabled={!c.keep} onChange={(on) => set(c.id, { forced: on })} label={`${t.kind} ${t.n} is forced`} />}
                  </td>
                </tr>
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function OutputEditor({
  recipe,
  onFolder,
  onOutput,
}: {
  recipe: Recipe;
  onFolder: (folder: string) => void;
  onOutput: (patch: Partial<Recipe["output"]>) => void;
}) {
  const { push } = useNotify();
  const choose = async () => {
    try {
      const { path } = await api.pickFolder("Where finished files go", recipe.output.folder);
      if (path) onFolder(path);
    } catch (e) {
      push("warn", "Could not open a folder picker", (e as Error).message);
    }
  };
  return (
    <div className="editor">
      <div className="bar">
        <div className="bar-title">
          <Eyebrow>OUTPUT</Eyebrow>
          <h2>Where finished files go</h2>
        </div>
      </div>
      <div className="editor-body">
        <Banner text="Outputs are written as .partial, checked, then renamed into place. The source is never changed, unless you turn on Edit the files in place below." />
        <section className="surface">
          <div className="form-row padded">
            <label>
              Folder
              <span className="help">
                {recipe.output.folder
                  ? recipe.output.folder
                  : "Not set: Settings > General > Output folder, or else an Amberkit folder beside each source."}
              </span>
            </label>
            <div className="row-actions">
              {recipe.output.folder && (
                <button className="btn small" onClick={() => onFolder("")}>
                  Use the default
                </button>
              )}
              <button className="btn small" onClick={choose}>
                <FolderOpen size={13} /> Choose…
              </button>
            </div>
          </div>
          <div className="form-row padded">
            <label>
              Container
              <span className="help">
                {recipe.output.container === "MP4"
                  ? "MP4 plays on more devices. It cannot hold fonts, picture-based subtitles (PGS, VobSub) or some audio formats (TrueHD, PCM): Amberkit says which before the job starts. ASS subtitles become plain text."
                  : "MKV holds everything: every audio and subtitle format, fonts and chapters."}
              </span>
            </label>
            <Segmented<string>
              value={recipe.output.container}
              onChange={(container) => onOutput({ container })}
              options={[
                { value: "MKV", label: "MKV" },
                { value: "MP4", label: "MP4" },
              ]}
            />
          </div>
          <div className="form-row padded">
            <label>
              Video only
              <span className="help">Leaves out audio, subtitles, fonts and chapters: the output has the picture alone.</span>
            </label>
            <Switch on={recipe.output.video_only} onChange={(video_only) => onOutput({ video_only })} label="Video only" />
          </div>
          <div className="form-row padded">
            <label>
              Edit the files in place
              <span className="help">
                Changes the files themselves instead of writing new ones: only their title and their tracks&apos; names, languages and Default and Forced
                flags, as set in Tracks &amp; names. Takes seconds, but there is no copy to go back to. Needs MKVToolNix and MKV files, with the video layers
                and Encode off, every track kept in its place, and no trim or output name.
              </span>
            </label>
            <Switch on={!!recipe.output.in_place} onChange={(in_place) => onOutput({ in_place })} label="Edit the files in place" />
          </div>
          <dl className="facts">
            <dt>File name</dt>
            <dd>The source's name, or the one typed in Tracks &amp; names (Settings &gt; Defaults &gt; Output naming pattern)</dd>
          </dl>
        </section>
      </div>
    </div>
  );
}
