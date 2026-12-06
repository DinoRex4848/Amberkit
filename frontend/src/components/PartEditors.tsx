import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { FakeCaret } from "./FakeCaret";
import { ChevronDown, ChevronsDown, ChevronUp, CircleAlert, FolderOpen, GripVertical, Info, Link2, ListOrdered, RotateCcw, Search, Unlink2 } from "lucide-react";
import { cleanName, mirrorEdit, stem } from "../lib/names";
import { batchName, combine, episodeOf, hasCounter, showGuess, type Place } from "../lib/rename";
import { Dialog } from "./Dialog";
import { api } from "../lib/api";
import { uiZoom } from "../lib/appearance";
import { useNotify } from "../lib/notify";
import type { AudioConvert, AudioFormats, Project, Recipe, Source, TitleEpisode, TitleGroup, TitleShow, Track, TrackChoice } from "../lib/types";
import { bitrate, flacDepth, simpleText } from "../lib/audio";


/** Groups whose names and titles are linked, remembered while Amberkit is open, per folder. */
const linkedGroups = new Map<string, Set<string>>();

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
 * Centre editor for Tracks. Files in the selected group whose tracks match
 * share a layout; each layout gets its own list, one below the other, and the
 * panel scrolls when there are many. Files in other groups are not shown:
 * they have their own recipe.
 */
export function TracksEditor({
  project,
  group,
  onTracks,
  off = false,
  languages = [],
  fold,
  audio,
}: {
  project: Project;
  group: string;
  /** Formats an audio track can be converted to (data/audio.toml). */
  audio?: AudioFormats;
  /** A layout's new arrangement, for every file of that layout in this group. */
  onTracks: (layout: string, tracks: TrackChoice[]) => void;
  /** Languages offered for tracks, Unknown first. */
  languages?: { code: string; name: string }[];
  /** Tracks is switched off in the recipe, so nothing set here is used. */
  off?: boolean;
  /** Settings > Tracks: fold away unticked audio or subtitles in languages not preferred. */
  fold?: { audio: boolean; subtitles: boolean };
}) {
  // The preferred languages that fold the others away, for each kind whose switch is on.
  const folding = {
    Audio: fold?.audio ? (project.preferred?.audio ?? []) : [],
    Subtitles: fold?.subtitles ? (project.preferred?.subtitles ?? []) : [],
  };
  const files = project.sources.filter((src) => src.group === group);
  const layouts = project.layouts
    .map((l) => ({ ...l, files: files.filter((f) => f.layout === l.id) }))
    .filter((l) => l.files.length > 0)
    // Numbered before hiding, so a layout keeps its number when others are hidden.
    .map((l, i) => ({ ...l, number: i + 1 }));
  // A layout whose files are all unticked is hidden until one is ticked again.
  const shown = layouts
    .map((l) => ({ ...l, total: l.files.length, files: l.files.filter((f) => f.ticked) }))
    .filter((l) => l.files.length > 0);
  const hidden = layouts.length - shown.length;
  const describe = (tracks: Track[]) => {
    const audio = tracks.filter((t) => t.kind === "Audio").length;
    const subs = tracks.filter((t) => t.kind === "Subtitles").length;
    return `${audio} audio · ${subs} subtitle${subs === 1 ? "" : "s"}`;
  };

  return (
    <div className="editor">
      <div className="bar">
        <div className="bar-title">
          <Eyebrow>TRACKS</Eyebrow>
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
        {off && (
          <div className="msg msg-warn banner">
            <CircleAlert size={14} />
            <span>Tracks is switched off in the recipe, so nothing set here is used: every track is copied from the source as it is. Turn the part on in the recipe to use it.</span>
          </div>
        )}
        <Banner text="These are the tracks in your files, in the order the outputs get them. Untick a track, the fonts or the chapters to leave them out; drag a track (or use its arrows) to move it; change its name or language; and choose which audio and subtitle track players pick first (Default) and which subtitles always show (Forced). Audio is copied as it is unless you choose a format and bitrate for it, or type its FFmpeg arguments with Advanced. Changes apply to every file in that layout in this group." />
        {shown.length === 0 && layouts.length > 0 && <p className="muted">Every file is unticked. Tick a file in Sources to see its tracks.</p>}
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
            <TrackTable
              found={layout.tracks}
              start={layout.start ?? []}
              arrangement={layout.files[0]?.tracks ?? []}
              languages={languages}
              folding={folding}
              audio={audio}
              onChange={(next) => onTracks(layout.id, next)}
            />
          </section>
        ))}
      </div>
    </div>
  );
}

/**
 * Centre editor for Metadata: each file's output name and title, in one list
 * for the selected group. Files in other groups are not shown: they have their
 * own recipe.
 */
export function MetadataEditor({
  project,
  group,
  onNames,
  ext = "mkv",
  off = false,
  titleService = "none",
}: {
  /** The title lookup service chosen in Settings ("none" until one is). */
  titleService?: string;
  project: Project;
  group: string;
  /** Change output names and titles: a function from each file to its new names. */
  onNames: (ids: string[], fn: (s: Source) => Partial<Source>) => void;
  /** The output's extension, from the recipe's container. */
  ext?: string;
  /** Metadata is switched off in the recipe, so nothing set here is used. */
  off?: boolean;
}) {
  const { push } = useNotify();
  // Layout ids (L1, L2…) are reused by every folder, so the links are kept per folder.
  const linkKey = project.path || project.name;
  const [linked, setLinked] = useState(() => new Set(linkedGroups.get(linkKey)));
  useEffect(() => setLinked(new Set(linkedGroups.get(linkKey))), [linkKey]);
  const [selected, setSelected] = useState<{ ids: string[]; anchor: string }>({ ids: [], anchor: "" });
  // Batch rename: a pattern for names and one for titles, and the episodes it leaves out (their boxes are
  // unticked). The boxes show what each episode would get until it is applied.
  // ``place`` puts the new text in place of what the boxes hold, or before or after it.
  const [batch, setBatch] = useState<{ name: string; title: string; place: Place; off: Set<string> } | null>(null);
  const lastBatch = useRef<{ name: string; title: string; place: Place }>({ name: "", title: "", place: "replace" });
  // Fetching titles: the popup is open, and what was last searched (kept while Amberkit is open).
  const [fetching, setFetching] = useState(false);
  const lastLookup = useRef<Lookup | null>(null);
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
    linkedGroups.set(linkKey, next);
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
    const planned = (field === "name" ? plannedName : plannedTitle).get(f.id);
    if (planned !== undefined) return planned;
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
  // Unticked files are left out of the list until they are ticked again. The name buttons work on the
  // files shown. The list is keyed by the group, which the rename bar and Link remember it by.
  const ticked = files.filter((f) => f.ticked);
  const hidden = files.length - ticked.length;
  const shown = ticked.length ? [{ id: group, files: ticked }] : [];

  // What batch rename would give each ticked episode, counting from the first ticked one. With names and
  // titles linked, a pattern typed in only one of the two fills both, as typing would.
  const plannedName = new Map<string, string>();
  const plannedTitle = new Map<string, string>();
  const batchFiles = batch ? ticked.filter((f) => !batch.off.has(f.id)) : [];
  if (batch) {
    const isLinked = linked.has(group);
    batchFiles.forEach((f, i) => {
      const made = (pattern: string, field: "name" | "title") => {
        const text = pattern.trim() ? batchName(pattern.trim(), i) : undefined;
        return text === undefined ? undefined : combine(textOf(f, field), text, batch.place);
      };
      const name = made(batch.name, "name");
      const title = made(batch.title, "title");
      if (name !== undefined) plannedName.set(f.id, cleanName(name));
      if (title !== undefined) plannedTitle.set(f.id, title);
      if (isLinked && name !== undefined && !batch.title.trim()) plannedTitle.set(f.id, name);
      if (isLinked && title !== undefined && !batch.name.trim()) plannedName.set(f.id, cleanName(title));
    });
  }
  const sameNames = plannedName.size > 1 && new Set([...plannedName.values()].map((t) => t.toLowerCase())).size < plannedName.size;
  const openBatch = () => {
    // Several episodes selected: only those start ticked.
    const chosen = selected.ids.length > 1 ? new Set(selected.ids) : null;
    setBatch({ ...lastBatch.current, off: new Set(chosen ? ticked.filter((f) => !chosen.has(f.id)).map((f) => f.id) : []) });
  };
  const applyBatch = () => {
    if (!batch) return;
    const ids = [...new Set([...plannedName.keys(), ...plannedTitle.keys()])];
    const [names, titles] = [new Map(plannedName), new Map(plannedTitle)];
    onNames(ids, (f) => ({
      ...(names.has(f.id) ? { outName: names.get(f.id) } : {}),
      ...(titles.has(f.id) ? { outTitle: titles.get(f.id) } : {}),
    }));
    lastBatch.current = { name: batch.name, title: batch.title, place: batch.place };
    setBatch(null);
  };
  const batchKeys = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      setBatch(null);
    } else if (e.key === "Enter") {
      e.preventDefault();
      applyBatch();
    }
  };
  const openFetch = () => {
    if (titleService === "none") {
      push("info", "Title lookup is off", "Choose TVMaze or TMDB in Settings > Metadata to fetch episode titles. Nothing is sent anywhere until you do.");
      return;
    }
    setFetching(true);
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
          <Eyebrow>METADATA</Eyebrow>
          <h2>
            {files.length} file{files.length === 1 ? "" : "s"}
            {project.groups.length > 1 && ` · group ${group}`}
          </h2>
          {hidden > 0 && (
            <span className="muted">
              {hidden} unticked file{hidden === 1 ? "" : "s"} not shown
            </span>
          )}
        </div>
      </div>
      <div className="editor-body">
        {off && (
          <div className="msg msg-warn banner">
            <CircleAlert size={14} />
            <span>Metadata is switched off in the recipe, so the output names and titles typed here are not used: outputs keep the source's. Turn the part on in the recipe to use them.</span>
          </div>
        )}
        <Banner text="Each file's output name (the finished file's name) and title (stored inside the file, shown by players). An empty box keeps the source's." />
        {shown.length === 0 && files.length > 0 && <p className="muted">Every file is unticked. Tick a file in Sources to see its name and title.</p>}
        {shown.map((layout) => (
              <section
                key={layout.id}
                className="surface episodes-box"
                onKeyDown={(e) => {
                  if (e.key === "Escape" && !(e.target instanceof HTMLInputElement)) setSelected({ ids: [], anchor: "" });
                  if (e.key === "F2" && e.shiftKey) {
                    e.preventDefault();
                    if (batch) setBatch(null);
                    else openBatch();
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
                    className={batch ? "btn small on" : "btn small"}
                    aria-pressed={!!batch}
                    title="Name many episodes at once with a counter, such as Show S01E(1,25) (Shift+F2)"
                    onClick={() => (batch ? setBatch(null) : openBatch())}
                  >
                    <ListOrdered size={13} /> Batch rename
                  </button>
                  <button
                    className="btn small"
                    title={
                      titleService === "none"
                        ? "Fetch episode titles from TVMaze or TMDB. Turn title lookup on in Settings > Metadata first."
                        : `Fetch the episodes' titles from ${titleService === "tmdb" ? "TMDB" : "TVMaze"}`
                    }
                    onClick={openFetch}
                  >
                    <Search size={13} /> Fetch titles…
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
                <div className="table-scroll">
                <table className="table episodes-table">
                  {/* Fixed columns, so opening Batch rename moves nothing: its tick boxes take the end of the
                      File column, which otherwise spans both. */}
                  <colgroup>
                    <col className="col-file" />
                    <col className="col-tick" />
                    <col />
                    <col />
                  </colgroup>
                  <thead>
                    <tr>
                      <th colSpan={batch ? 1 : 2}>File</th>
                      {batch && <th className="col-tick" />}
                      <th>Output name</th>
                      <th>Title</th>
                    </tr>
                    {batch && (
                      <tr className="batch-row" onKeyDown={batchKeys}>
                        <th>
                          <span className="batch-help">
                            <span>Batch rename</span>
                            <span className="muted small">
                              <code>(1,25)</code> counts 01 to 25 down the ticked episodes
                            </span>
                            <PlaceChoice value={batch.place} onChange={(place) => setBatch({ ...batch, place })} />
                          </span>
                        </th>
                        <th className="col-tick">
                          <span className="row batch-actions">
                            <button className="btn small primary" disabled={!plannedName.size && !plannedTitle.size} onClick={applyBatch} title="Set the names and titles shown (Enter)">
                              Apply
                            </button>
                            <button className="btn small" onClick={() => setBatch(null)} title="Close without changing anything (Esc)">
                              Cancel
                            </button>
                          </span>
                        </th>
                        <th>
                          <span className="name-cell">
                            <input
                              className="input cell-input"
                              autoFocus
                              value={batch.name}
                              placeholder="Show Name S01E(1,25)"
                              aria-label="Output names to give the ticked episodes"
                              spellCheck={false}
                              onChange={(e) => setBatch({ ...batch, name: e.target.value })}
                            />
                            <span className="muted">.{ext}</span>
                          </span>
                        </th>
                        <th>
                          <input
                            className="input cell-input wide"
                            value={batch.title}
                            placeholder="Show Name S01E(1,25)"
                            aria-label="Titles to give the ticked episodes"
                            spellCheck={false}
                            onChange={(e) => setBatch({ ...batch, title: e.target.value })}
                          />
                        </th>
                      </tr>
                    )}
                    {batch && sameNames && (
                      <tr className="batch-row">
                        <th colSpan={4}>
                          <div className="msg msg-warn">
                            <CircleAlert size={14} />
                            <span>
                              Some episodes would get the same name{hasCounter(batch.name) ? "" : ": add a counter such as (1,25)"}. Start refuses outputs that would overwrite each
                              other.
                            </span>
                          </div>
                        </th>
                      </tr>
                    )}
                  </thead>
                  <tbody>
                    {layout.files.map((src) => (
                      <tr key={src.id} className={selected.ids.includes(src.id) ? "sel" : undefined}>
                        <td
                          colSpan={batch ? 1 : 2}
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
                        {batch && (
                          <td className="col-tick">
                            <Checkbox
                              on={!batch.off.has(src.id)}
                              label={`Rename ${src.name}`}
                              onChange={(on) => {
                                const off = new Set(batch.off);
                                if (on) off.delete(src.id);
                                else off.add(src.id);
                                setBatch({ ...batch, off });
                              }}
                            />
                          </td>
                        )}
                        <td>
                          <span className="name-cell">
                            <span className="caret-host">
                              <input
                                ref={(el) => {
                                  boxes.current[`name:${src.id}`] = el;
                                }}
                                className={["input cell-input", mirroring === "name" && multi(src.id) ? "mirroring" : "", plannedName.has(src.id) ? "previewing" : ""].join(" ").trim()}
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
                              className={["input cell-input wide", mirroring === "title" && multi(src.id) ? "mirroring" : "", plannedTitle.has(src.id) ? "previewing" : ""].join(" ").trim()}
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
        ))}
      </div>
      {fetching && (
        <FetchTitles
          files={ticked}
          service={titleService === "tmdb" ? "TMDB" : "TVMaze"}
          linked={linked.has(group)}
          start={lastLookup.current}
          onClose={(kept) => {
            lastLookup.current = kept;
            setFetching(false);
          }}
          onApply={(titles) => {
            const isLinked = linked.has(group);
            onNames([...titles.keys()], (f) => {
              const text = titles.get(f.id) ?? "";
              return isLinked ? { outTitle: text, outName: cleanName(text) } : { outTitle: text };
            });
          }}
        />
      )}
    </div>
  );
}

/** Where new text goes in a box: in place of what it holds, or before or after it (joined by " - "). */
function PlaceChoice({ value, onChange }: { value: Place; onChange: (place: Place) => void }) {
  return (
    <Segmented<Place>
      value={value}
      onChange={onChange}
      options={[
        { value: "replace", label: "Replace" },
        { value: "before", label: "Before" },
        { value: "after", label: "After" },
      ]}
    />
  );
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
  /** In list order: the episode the first ticked file is. */
  from: number;
  /** Where a title found goes: in place of the file's title, or before or after it. */
  place: Place;
  /** A TMDB episode group to number the episodes by; "" for the service's own seasons. */
  group: string;
  /** The show's own seasons and its episode groups, once fetched for ``show``. */
  orders: { show: string; seasons: number[]; groups: TitleGroup[] } | null;
  episodes: TitleEpisode[];
  busy: boolean;
  error: string;
}

const LOOKUP_START: Lookup = { query: "", shows: [], show: "", season: 1, match: "names", from: 1, place: "replace", group: "", orders: null, episodes: [], busy: false, error: "" };

/** An episode group to start from when the files need seasons the service's own list does not have (TMDB
 *  lists some long anime as one season): one numbered in seasons that covers them, the fullest first. */
function groupFor(orders: { seasons: number[]; groups: TitleGroup[] }, needed: number[]): string {
  if (!orders.groups.length || needed.every((n) => orders.seasons.includes(n))) return "";
  const most = Math.max(...needed);
  const fits = orders.groups
    .filter((g) => g.seasons >= most)
    .sort((a, b) => Number(/season/i.test(b.name)) - Number(/season/i.test(a.name)) || b.episodes - a.episodes);
  return fits[0]?.id ?? "";
}

/** The title looked up for the file at ``index`` of those ticked, if one was found. */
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

/** The Fetch titles popup: find the show, match the files to its episodes, and fill in their titles. */
function FetchTitles({
  files,
  service,
  linked,
  start,
  onApply,
  onClose,
}: {
  files: Source[];
  /** The service's name, for the words. */
  service: string;
  linked: boolean;
  /** What was searched last time, to start from. */
  start: Lookup | null;
  onApply: (titles: Map<string, string>) => void;
  /** Closed, with what was searched, to start from next time. */
  onClose: (kept: Lookup) => void;
}) {
  const first = files[0];
  const [l, setL] = useState<Lookup>(
    () =>
      start ?? {
        ...LOOKUP_START,
        query: first ? showGuess({ name: first.name, title: first.title ?? "" }) : "",
        season: episodeOf(first?.name ?? "").season ?? 1,
      },
  );
  const set = (patch: Partial<Lookup>) => setL((x) => ({ ...x, ...patch }));
  const [off, setOff] = useState<Set<string>>(new Set());
  const query = useRef<HTMLInputElement>(null);
  // Into the show's name (the dialog itself focuses its main button first).
  useEffect(() => {
    const t = window.setTimeout(() => query.current?.focus(), 0);
    return () => window.clearTimeout(t);
  }, []);

  const search = async () => {
    set({ busy: true, error: "", shows: [], show: "", group: "", orders: null, episodes: [] });
    try {
      const r = await api.titleSearch(l.query);
      set({ busy: false, shows: r.shows, show: r.shows[0]?.id ?? "", error: r.shows.length ? "" : "No show of that name was found." });
    } catch (e) {
      set({ busy: false, error: (e as Error).message });
    }
  };
  const chosen = files.filter((f) => !off.has(f.id));
  const seasons = [...new Set(l.match === "names" ? chosen.map((f) => episodeOf(f.outName || f.name).season ?? l.season) : [l.season])].sort((a, b) => a - b);
  // A show picked: how its episodes can be numbered. The files' seasons decide whether to start from an
  // episode group.
  useEffect(() => {
    if (!l.show || l.orders?.show === l.show) return;
    const show = l.show;
    let stale = false;
    set({ busy: true, error: "" });
    api
      .titleOrders(show)
      .then((r) => !stale && setL((x) => ({ ...x, busy: false, orders: { show, ...r }, group: groupFor(r, seasons) })))
      .catch(() => !stale && setL((x) => ({ ...x, busy: false, orders: { show, seasons: [], groups: [] }, group: "" })));
    return () => {
      stale = true;
    };
  }, [l.show]);
  const episodesKey = l.show && l.orders?.show === l.show ? `${l.show}|${seasons.join(",")}|${l.group}` : "";
  useEffect(() => {
    if (!episodesKey) return;
    const [show, list, group] = episodesKey.split("|");
    let stale = false;
    set({ busy: true, error: "" });
    api
      .titleEpisodes(show, list ? list.split(",").map(Number) : [], group)
      .then((r) => !stale && set({ busy: false, episodes: r.episodes, error: r.episodes.length ? "" : "That show has no episodes listed for that season." }))
      .catch((e: Error) => !stale && set({ busy: false, episodes: [], error: e.message }));
    return () => {
      stale = true;
    };
  }, [episodesKey]);

  // Each file's new title: the one found, in place of the title it has or before or after it.
  const found = new Map<string, string>();
  chosen.forEach((f, i) => {
    const title = lookedUp(l, f, i);
    if (title !== undefined) found.set(f.id, combine(f.outTitle || f.title || "", title, l.place));
  });
  const close = () => onClose({ ...l, busy: false, error: "" });
  const apply = () => {
    onApply(found);
    close();
  };
  const what = linked ? "names and titles" : found.size === 1 ? "title" : "titles";

  return (
    <Dialog
      title="Fetch titles"
      icon={<Search size={16} />}
      wide
      onClose={close}
      actions={
        <>
          <button className="btn" onClick={close}>
            Cancel
          </button>
          <button className="btn primary" disabled={!found.size} onClick={apply}>
            {found.size ? `Set ${found.size} ${what}` : "Set titles"}
          </button>
        </>
      }
    >
      <div className="fetch-titles">
        <div className="row fetch-search">
          <input
            ref={query}
            className="input grow"
            value={l.query}
            placeholder="The show's name"
            aria-label="Show to look up"
            spellCheck={false}
            onChange={(e) => set({ query: e.target.value })}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                if (l.query.trim() && !l.busy) void search();
              }
            }}
          />
          <button className="btn small" onClick={() => void search()} disabled={!l.query.trim() || l.busy}>
            Search
          </button>
        </div>
        {l.shows.length > 0 && (
          <div className="row rename-row">
            <Select
              value={l.show}
              options={l.shows.map((sh) => ({ value: sh.id, label: sh.year ? `${sh.name} (${sh.year})` : sh.name }))}
              onChange={(show) => set({ show })}
              label="Show"
            />
            {(l.orders?.groups.length ?? 0) > 0 && (
              <Select
                value={l.group}
                options={[
                  { value: "", label: `${service}'s own seasons` },
                  ...(l.orders?.groups ?? []).map((g) => ({
                    value: g.id,
                    label: `${g.name}${g.kind ? ` (${g.kind})` : ""} · ${g.seasons} part${g.seasons === 1 ? "" : "s"}, ${g.episodes} episodes`,
                  })),
                ]}
                onChange={(group) => set({ group })}
                label="Episode order"
              />
            )}
            <label className="row rename-start" title="The season of files whose names carry none">
              Season
              <input
                className="input"
                type="number"
                min={0}
                value={l.season}
                aria-label="Season"
                onChange={(e) => set({ season: Math.max(0, Math.floor(Number(e.target.value) || 0)) })}
              />
            </label>
            <Segmented<"names" | "order">
              value={l.match}
              onChange={(match) => set({ match })}
              options={[
                { value: "names", label: "By episode numbers in the names" },
                { value: "order", label: "In list order" },
              ]}
            />
            {l.match === "order" && (
              <label className="row rename-start" title="The episode the first ticked file is">
                From episode
                <input
                  className="input"
                  type="number"
                  min={0}
                  value={l.from}
                  aria-label="From episode"
                  onChange={(e) => set({ from: Math.max(0, Math.floor(Number(e.target.value) || 0)) })}
                />
              </label>
            )}
            {l.busy && <span className="muted small">Looking up…</span>}
          </div>
        )}
        <div className="row rename-row">
          <span className="muted small">Put each title found</span>
          <PlaceChoice value={l.place} onChange={(place) => set({ place })} />
          <span className="muted small">{l.place === "replace" ? "in place of the file's title" : `the file's title, joined by " - "`}</span>
        </div>
        {l.error && (
          <div className="msg msg-warn">
            <CircleAlert size={14} />
            <span>
              {l.error}
              {!l.group && (l.orders?.groups.length ?? 0) > 0 ? ` ${service} may list this show in fewer seasons than it was broadcast in: try another Episode order.` : ""}
            </span>
          </div>
        )}
        <div className="table-scroll fetch-list">
          <table className="table">
            <thead>
              <tr>
                <th className="col-tick">
                  <Checkbox on={off.size === 0} label="Tick every file" onChange={(on) => setOff(new Set(on ? [] : files.map((f) => f.id)))} />
                </th>
                <th>File</th>
                <th>New title</th>
              </tr>
            </thead>
            <tbody>
              {files.map((f) => (
                <tr key={f.id}>
                  <td className="col-tick">
                    <Checkbox
                      on={!off.has(f.id)}
                      label={`Fetch a title for ${f.name}`}
                      onChange={(on) => {
                        const next = new Set(off);
                        if (on) next.delete(f.id);
                        else next.add(f.id);
                        setOff(next);
                      }}
                    />
                  </td>
                  <td className="muted">{f.name}</td>
                  <td className={found.has(f.id) ? "" : "muted"}>{found.get(f.id) ?? (off.has(f.id) ? "Left as it is" : l.episodes.length ? "No match: left as it is" : "")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted small rename-help">
          Titles come from {service} (only the show&apos;s name typed here is sent). Each ticked file gets the title of its episode: by the season and episode numbers in its
          name (the output name typed for it, else the source&apos;s), or counting in list order from the first ticked file.
          {linked ? " Names and titles are linked, so the names follow." : ""}
        </p>
      </div>
    </Dialog>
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
  folding,
  audio,
  onChange,
}: {
  audio?: AudioFormats;
  /** Preferred languages by kind: other languages, while unticked, are folded under Show more. Empty folds nothing. */
  folding: { Audio: string[]; Subtitles: string[] };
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
  // A track's language as preferred languages are compared: the one chosen here, else the source's.
  const langOf = (c: TrackChoice) => (c.lang ?? byId.get(c.id)?.usual ?? byId.get(c.id)?.code ?? "und").toLowerCase();
  // Sections whose folded languages are shown.
  const [unfolded, setUnfolded] = useState<Set<string>>(() => new Set());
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

  // Audio, subtitles, and fonts and chapters each get a heading and a list of their own, which scrolls
  // past MAX_TRACK_ROWS tracks so a file with many subtitle languages does not make the page endless.
  const sectionOf = (k: string) => (k === "Audio" ? "AUDIO" : k === "Subtitles" ? "SUBTITLES" : "FONTS & CHAPTERS");
  const sections: { title: string; kind: string; rows: TrackChoice[] }[] = [];
  for (const c of rows) {
    const title = sectionOf(kindOf(c.id));
    const last = sections[sections.length - 1];
    if (last?.title === title) last.rows.push(c);
    else sections.push({ title, kind: kindOf(c.id), rows: [c] });
  }
  /** Untick every track of a section at once. */
  const keepAll = (ids: string[], keep: boolean) => onChange(rows.map((c) => (ids.includes(c.id) ? { ...c, keep } : c)));
  const columns = (
    <colgroup>
      <col className="col-move" />
      <col className="col-keep" />
      <col className="col-track" />
      <col className="col-lang" />
      <col className="col-name" />
      <col className="col-flag" />
      <col className="col-flag" />
      <col className="col-format" />
      <col className="col-rate" />
      <col className="col-adv" />
    </colgroup>
  );

  const renderRow = (c: TrackChoice) => {
    const t = byId.get(c.id)!;
    const media = t.kind === "Audio" || t.kind === "Subtitles";
    const same = rows.filter((x) => kindOf(x.id) === t.kind);
    const place = same.findIndex((x) => x.id === c.id);
    return (
      <tr
        key={c.id}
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
        {t.kind === "Audio" && audio ? (
          <AudioCells track={t} convert={c.convert} formats={audio} onChange={(convert) => set(c.id, { convert })} />
        ) : (
          <>
            <td />
            <td />
            <td />
          </>
        )}
      </tr>
    );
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
        <div className="track-sheet">
          <table className="table track-table">
            {columns}
            <thead>
              <tr>
                <th aria-label="Move" />
                <th>Keep</th>
                <th>Track</th>
                <th>Language</th>
                <th>Name</th>
                <th title="The track players pick first">Default</th>
                <th title="Subtitles shown even when subtitles are off (signs, songs, foreign lines)">Forced</th>
                <th title="Audio: copied as it is, or converted to another format">Format</th>
                <th title="Audio: how much space the converted sound gets; the bitrate follows the track's channels">Bitrate</th>
                <th title="Audio: type the track's FFmpeg arguments instead">Advanced</th>
              </tr>
            </thead>
          </table>
          {sections.map((sec) => {
            const ids = sec.rows.map((c) => c.id);
            const kept = sec.rows.filter((c) => c.keep).length;
            // Folded: unticked tracks in a language not preferred (an unknown language is never folded, and a
            // ticked track always stays in view, so nothing going into the output is out of sight).
            const preferred = sec.kind === "Audio" || sec.kind === "Subtitles" ? folding[sec.kind] : [];
            const folds = (c: TrackChoice) => {
              const lang = langOf(c);
              return preferred.length > 0 && !c.keep && lang !== "und" && !preferred.includes(lang);
            };
            const folded = sec.rows.filter(folds);
            const open = unfolded.has(sec.title);
            const visible = open ? sec.rows : sec.rows.filter((c) => !folds(c));
            const media = sec.kind === "Audio" || sec.kind === "Subtitles";
            const what = sec.kind === "Audio" ? "audio tracks" : "subtitle tracks";
            return (
              <div key={sec.title} className="track-group">
                <div className="track-section">
                  <Eyebrow small>{sec.title}</Eyebrow>
                  <span className="muted small">
                    {kept} of {sec.rows.length} kept
                  </span>
                  {visible.length > MAX_TRACK_ROWS && (
                    <span className="scroll-hint">
                      <ChevronsDown size={12} /> Scroll for all {visible.length}
                    </span>
                  )}
                  <span className="grow" />
                  {media && sec.rows.length > 1 && (
                    <button
                      className="btn small"
                      title={`Untick every ${what.slice(0, -1)} in this layout`}
                      disabled={kept === 0}
                      onClick={() => keepAll(ids, false)}
                    >
                      Untick all
                    </button>
                  )}
                </div>
                <TrackScroll>
                  <table className="table track-table">
                    {columns}
                    <tbody
                      // Leaving the list, not just moving between the parts of a row, takes the line away (rows
                      // have many parts, and leaving each one would make the line flicker).
                      onDragLeave={(e) => {
                        if (!(e.relatedTarget instanceof Node) || !e.currentTarget.contains(e.relatedTarget)) setOver(null);
                      }}
                    >
                      {visible.map(renderRow)}
                    </tbody>
                  </table>
                </TrackScroll>
                {folded.length > 0 && (
                  <button
                    className="track-fold"
                    aria-expanded={open}
                    onClick={() =>
                      setUnfolded((u) => {
                        const next = new Set(u);
                        if (open) next.delete(sec.title);
                        else next.add(sec.title);
                        return next;
                      })
                    }
                  >
                    {open ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                    {open
                      ? `Fold away ${folded.length} other language${folded.length === 1 ? "" : "s"}`
                      : `Show ${folded.length} more in other languages (${shortList([...new Set(folded.map(langOf))])})`}
                  </button>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}

/**
 * An audio track's conversion: format and bitrate, and Advanced, which swaps the two for the track's own
 * FFmpeg arguments. Copy keeps the track as it is.
 */
function AudioCells({
  track,
  convert,
  formats,
  onChange,
}: {
  track: Track;
  convert?: AudioConvert;
  formats: AudioFormats;
  onChange: (convert: AudioConvert | undefined) => void;
}) {
  const what = `audio ${track.n}`;
  const channels = track.channels ?? 2;
  const fmt = formats.formats.find((f) => f.id === convert?.format);
  const quality = convert?.quality ?? "high";
  const advanced = !!convert?.advanced;
  const setAdvanced = (on: boolean) => {
    if (on) {
      // Advanced starts from what Simple mode would write (Opus at High for a copied track), or from what was
      // typed before.
      const base: AudioConvert = convert ?? { format: formats.formats[0]?.id ?? "opus", quality: "high" };
      onChange({ ...base, advanced: true, args: base.args?.trim() ? base.args : simpleText(formats, base, channels) });
    } else if (convert) onChange({ ...convert, advanced: false });
  };
  return (
    <>
      {advanced ? (
        <td colSpan={2}>
          <AudioArgs value={convert?.args ?? ""} label={`FFmpeg arguments for ${what}`} onChange={(args) => onChange({ ...convert!, args })} />
        </td>
      ) : (
        <>
          <td>
            <Select
              value={convert?.format ?? "copy"}
              options={[{ value: "copy", label: "Copy" }, ...formats.formats.map((f) => ({ value: f.id, label: f.label }))]}
              onChange={(format) => onChange(format === "copy" ? undefined : { ...convert, format, quality })}
              label={`Format of ${what}`}
            />
          </td>
          <td>
            {!fmt ? (
              <span className="muted small">As it is</span>
            ) : fmt.lossless ? (
              <span className="muted small" title="FLAC keeps the source's bit depth: 16-bit stays 16-bit, 24-bit stays 24-bit">
                Lossless · {flacDepth(track.bits)}-bit
              </span>
            ) : (
              <Select
                value={quality}
                options={formats.presets.map((p) => ({ value: p.id, label: `${p.label} · ${bitrate(fmt, p.id, channels)}k` }))}
                onChange={(q) => onChange({ ...convert!, quality: q })}
                label={`Bitrate of ${what}`}
              />
            )}
          </td>
        </>
      )}
      <td>
        <Switch on={advanced} onChange={setAdvanced} label={`Type FFmpeg arguments for ${what}`} />
      </td>
    </>
  );
}

/** An audio track's Advanced arguments, checked as they are typed (after a short pause). */
function AudioArgs({ value, label, onChange }: { value: string; label: string; onChange: (v: string) => void }) {
  const [problems, setProblems] = useState<string[]>([]);
  useEffect(() => {
    const timer = window.setTimeout(() => {
      api
        .audioCheck(value)
        .then((r) => setProblems(r.problems.filter((p) => p.level === "error").map((p) => (p.token ? `${p.token}: ${p.message}` : p.message))))
        .catch(() => setProblems([]));
    }, 300);
    return () => window.clearTimeout(timer);
  }, [value]);
  return (
    <div className="audio-args">
      <input
        className={problems.length ? "input cell-input wide mono invalid" : "input cell-input wide mono"}
        value={value}
        spellCheck={false}
        placeholder="-c:a libopus -b:a 256k"
        aria-label={label}
        aria-invalid={problems.length > 0}
        title={problems.length ? problems.join("\n") : "FFmpeg audio arguments for this track. No track number is needed: Amberkit adds it."}
        onChange={(e) => onChange(e.target.value)}
      />
      {problems.length > 0 && <span className="audio-args-error small">{problems[0]}</span>}
    </div>
  );
}

/** A few codes, then how many more: "ger, ita, fre and 9 more". */
function shortList(codes: string[], most = 5): string {
  return codes.length <= most ? codes.join(", ") : `${codes.slice(0, most).join(", ")} and ${codes.length - most} more`;
}

/** The most tracks a section of the track list shows before it scrolls. */
const MAX_TRACK_ROWS = 5;

/**
 * A section's list of tracks: as tall as MAX_TRACK_ROWS rows, plus a peek at the next one, and it
 * scrolls when there are more. A shadow at the top or bottom edge shows there is more that way.
 */
function TrackScroll({ children }: { children: React.ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [max, setMax] = useState<number | undefined>(undefined);
  const [edges, setEdges] = useState({ above: false, below: false });
  const update = () => {
    const el = ref.current;
    if (!el) return;
    const above = el.scrollTop > 1;
    const below = el.scrollTop + el.clientHeight < el.scrollHeight - 1;
    setEdges((e) => (e.above === above && e.below === below ? e : { above, below }));
  };
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const rows = el.querySelectorAll<HTMLElement>("tbody > tr");
    let next: number | undefined;
    if (rows.length > MAX_TRACK_ROWS) {
      // Measured, so it holds at any interface size: the top of the list to the bottom of the last row
      // shown, and a third of the next row, so a cut-off row says there is more.
      const top = el.getBoundingClientRect().top - el.scrollTop * uiZoom();
      const last = rows[MAX_TRACK_ROWS - 1].getBoundingClientRect();
      const peek = rows[MAX_TRACK_ROWS].getBoundingClientRect().height / 3;
      next = Math.round((last.bottom - top + peek) / uiZoom());
    }
    setMax((m) => (m === next ? m : next));
    update();
  });
  return (
    <div className={["track-scroll-wrap", edges.above ? "more-above" : "", edges.below ? "more-below" : ""].join(" ").trim()}>
      <div ref={ref} className={max ? "track-scroll scrolls" : "track-scroll"} style={max ? { maxHeight: max } : undefined} onScroll={update}>
        {children}
      </div>
    </div>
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
                flags, as set in Tracks and Metadata. Takes seconds, but there is no copy to go back to. Needs MKVToolNix and MKV files, with the video layers
                and Encode off, every track kept in its place, and no trim or output name.
              </span>
            </label>
            <Switch on={!!recipe.output.in_place} onChange={(in_place) => onOutput({ in_place })} label="Edit the files in place" />
          </div>
          <dl className="facts">
            <dt>File name</dt>
            <dd>The source's name, or the one typed in Metadata (Settings &gt; Defaults &gt; Output naming pattern)</dd>
          </dl>
        </section>
      </div>
    </div>
  );
}
