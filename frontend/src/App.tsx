import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { CircleAlert, TriangleAlert, Unplug } from "lucide-react";
import { SettingsPanel } from "./components/SettingsPanel";
import { StartDialog, type ExistingAnswer, type StartPrompts } from "./components/StartDialog";
import { Dialog } from "./components/Dialog";
import { NameDialog } from "./components/NameDialog";
import { WhenDoneDialog } from "./components/WhenDoneDialog";
import { Checkbox } from "./components/controls";
import type { SourceSelection } from "./components/SourcesPanel";
import { TopBar, type Section } from "./components/TopBar";
import type { CompareMode } from "./components/PreviewStage";
import { api, ApiError, type StartBatch } from "./lib/api";
import { applyAppearance } from "./lib/appearance";
import { useNotify } from "./lib/notify";
import { ProjectSaves } from "./lib/projectSaves";
import { ProgressProvider } from "./lib/progress";
import { bindings, findShortcut, isControl, isTextEntry, isTyping, ShortcutContext, textEditingKey } from "./lib/shortcuts";
import { isChanged, savedOf } from "./lib/recipes";
import { namesOf, tracksChanged } from "./lib/names";
import type { Bootstrap, FilterEntry, FilterUpdate, Layer, LogLine, ModelsInfo, Profile, Project, QueueItem, Recipe, RecipeEntry, RuntimeStatus, Skipped, Source, StartCheck, Theme, TrackChoice, Values } from "./lib/types";
import { LibraryView } from "./views/LibraryView";
import { WorkView } from "./views/WorkView";

/** What the project file keeps (see core/project.py: state_of): groups with their recipes, and per file its
 *  group, checkbox state, typed names, track arrangement and trim. */
function projectState(p: Project) {
  return {
    groups: p.groups.map((g) => ({ id: g.id, kind: g.kind, recipe: g.recipe })),
    files: Object.fromEntries(
      p.sources.map((s) => [
        s.id,
        {
          group: s.group,
          ticked: s.ticked,
          name: s.outName?.trim() ?? "",
          ...(s.outTitle?.trim() ? { title: s.outTitle.trim() } : {}),
          ...(tracksChanged(s, p.layouts) ? { tracks: s.tracks } : {}),
          ...(s.trim ? { trim: s.trim } : {}),
        },
      ]),
    ),
  };
}

/** A question with one action, such as replacing changes or deleting a file. */
interface Confirm {
  title: string;
  body: string;
  action: string;
  danger?: boolean;
  run: () => void;
  /** The other answer, when it does something too (otherwise "Cancel"). */
  other?: { label: string; run: () => void };
  /** A prompt from prompts.toml that can remember its answer: its setting key and the value for each answer. */
  remember?: { key: string; yes: string; no: string };
}

/** A filter layer given a saved filter's new version, keeping the layer's place, switch and values. */
function takeNewVersion(old: Layer, fresh: Layer): Layer {
  const values = new Map(old.settings.map((s) => [s.id, s.value]));
  return { ...fresh, id: old.id, enabled: old.enabled, settings: fresh.settings.map((s) => ({ ...s, value: values.get(s.id) ?? s.value })) };
}

/** Asking for a name: saving a recipe or an encoder profile. */
interface NameAsk {
  title: string;
  initial: string;
  description?: string;
  note?: string;
  /** Resolves true when it worked, so the dialog closes. */
  submit: (name: string, description: string) => Promise<boolean>;
}


/** Keys a focused button, switch or slider uses itself; other plain keys still reach shortcuts. */
const CONTROL_KEYS = new Set([" ", "Enter", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown"]);
const BUTTON_KEYS = new Set([" ", "Enter"]);

/** Shortcuts handled inside a view: passed on as an "amberkit:shortcut" event. */
const VIEW_SHORTCUTS = new Set([
  "zoom_in", "zoom_out", "zoom_reset", "toggle_layer", "layer_up", "layer_down",
  "frame_back", "frame_forward", "second_back", "second_forward", "trim_start", "trim_end", "trim_clear", "compare_mode",
]);

/** Actions the app handles or passes to a view. */
const WIRED_SHORTCUTS = new Set([
  "section_work", "section_library", "settings", "open_folder", "start_queue", "toggle_sources", "rescan",
  "save_recipe", "remove_selected", "undo", "redo", ...VIEW_SHORTCUTS,
]);

/** Ask the Work view to open a part of the recipe (after it shows again, so on the next frame). */
const showPart = (sel: { part: string; id?: string }) =>
  window.setTimeout(() => window.dispatchEvent(new CustomEvent("amberkit:show", { detail: sel })), 0);

/** What Undo and Redo cover: every group's recipe, which group each file is in, and each file's trim, track
 *  arrangement, output name and title. */
const undoState = (p: Project) =>
  JSON.stringify({
    groups: p.groups,
    membership: Object.fromEntries(p.sources.map((s) => [s.id, s.group])),
    trims: Object.fromEntries(p.sources.map((s) => [s.id, s.trim ?? null])),
    files: Object.fromEntries(p.sources.map((s) => [s.id, { tracks: s.tracks, name: s.outName ?? null, title: s.outTitle ?? null }])),
  });

/** New files (added, or found by a refresh) join their layout's arrangement in their group: a layout in a
 *  group always means one arrangement, so a 13th episode gets the tracks the other 12 were given. */
function adoptArrangements(p: Project, isNew: (s: Source) => boolean): Project {
  return {
    ...p,
    sources: p.sources.map((s) => {
      if (!isNew(s)) return s;
      const like = p.sources.find((x) => !isNew(x) && x.group === s.group && x.layout === s.layout);
      return like ? { ...s, tracks: like.tracks } : s;
    }),
  };
}


export function App() {
  const notify = useNotify();
  const [boot, setBoot] = useState<Bootstrap | null>(null);
  const [fatal, setFatal] = useState<string | null>(null);
  const [values, setValues] = useState<Values>({});
  const [themes, setThemes] = useState<Theme[]>([]);
  const [project, setProjectState] = useState<Project | null>(null);
  const [section, setSection] = useState<Section>("work");
  const [settingsOpen, setSettingsOpen] = useState(false);
  // Remembered while the app is open, back to General after a restart.
  const [settingsCategory, setSettingsCategory] = useState("general");
  const [selection, setSelection] = useState<SourceSelection>({ ids: [], focus: "", anchor: "" });
  const [connected, setConnected] = useState(true);
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [queuePaused, setQueuePaused] = useState(false);
  const [log, setLog] = useState<LogLine[]>([]);
  const [models, setModels] = useState<ModelsInfo>({ models: [], problems: [], folder: "" });
  const [runtime, setRuntime] = useState<RuntimeStatus | null>(null);
  const [startCheck, setStartCheck] = useState<{ check: StartCheck; batches: StartBatch[]; ask: StartPrompts; existing: ExistingAnswer } | null>(null);
  const everConnected = useRef(false);
  const modelJobsDone = useRef(new Set<string>());
  const [closeAsk, setCloseAsk] = useState(false);
  const [recipes, setRecipes] = useState<RecipeEntry[]>([]);
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const [nameAsk, setNameAsk] = useState<NameAsk | null>(null);
  const [filters, setFilters] = useState<FilterEntry[]>([]);
  const [remember, setRemember] = useState(false);
  useEffect(() => setRemember(false), [confirm]);
  // The project as last saved (or opened), so opening a folder writes nothing until something changes.
  const saves = useRef(new ProjectSaves());
  // Undo and redo: snapshots of recipes and groups. Quick runs of changes (a slider drag) are one step.
  const history = useRef<{ past: string[]; future: string[]; last: string; burst?: number; applying: boolean }>({ past: [], future: [], last: "", applying: false });

  useEffect(() => {
    api
      .bootstrap()
      .then((b) => {
        setBoot(b);
        setValues(b.settings.values);
        setThemes(b.themes.themes);
        setProjectState(b.project);
        saves.current.saved = JSON.stringify(projectState(b.project));
        setRecipes(b.project.recipes);
        setProfiles(b.profiles);
        setFilters(b.filters.filters);
        if (b.project.filterUpdates?.length) window.setTimeout(() => offerFilterUpdates.current(b.project.filterUpdates!, b.filters.filters, b.settings.values), 0);
        setQueue(b.queue);
        setQueuePaused(b.queuePaused);
        b.queue.filter((j) => j.state === "done").forEach((j) => modelJobsDone.current.add(j.id));
        setLog(b.log);
        setModels(b.models);
        const first = b.project.preview.source;
        setSelection({ ids: first ? [first] : [], focus: first, anchor: first });
        api.runtime().then(setRuntime).catch(() => undefined);
        // One toast for all of them: separate toasts would push each other off screen.
        const problems = [...b.settings.problems, ...b.themes.problems];
        if (problems.length === 1) notify.push("warn", "Settings problem", problems[0]);
        else if (problems.length > 1) notify.push("warn", `${problems.length} settings problems`, problems.join("\n"));
      })
      .catch((e: ApiError) => setFatal(e.status === 401 ? "This page was opened without its session key. Open Amberkit from its window or from the address `amberkit serve` prints." : e.message));
  }, [notify]);

  useEffect(() => {
    if (themes.length) applyAppearance(themes, values);
  }, [themes, values]);

  // Pick up theme files added or edited while Amberkit was open.
  useEffect(() => {
    if (!settingsOpen) return;
    api
      .themes()
      .then((r) => {
        setThemes(r.themes);
        if (r.problems.length) notify.push("warn", r.problems.length === 1 ? "A theme file was skipped" : `${r.problems.length} theme files were skipped`, r.problems.join("\n"));
      })
      .catch(() => undefined);
  }, [settingsOpen, notify]);

  // Progress itself is kept by ProgressProvider, so ticks do not re-render the app.
  const onConnection = useCallback((open: boolean) => {
    if (open) everConnected.current = true;
    setConnected(open);
  }, []);
  const onLog = useCallback((line: LogLine) => setLog((l) => [...l.slice(-999), line]), []);
  // The countdown to sleep or shut down when the queue finishes, if one is running.
  const [whenDone, setWhenDone] = useState<{ action: string; at: number } | null>(null);
  const onWhenDone = useCallback((action: string, at: number) => setWhenDone(action && at ? { action, at } : null), []);

  const modelsRef = useRef(models);
  modelsRef.current = models;

  // When a conversion or engine build finishes, the model list (with its engines) is read again.
  const onQueue = useCallback(
    (q: QueueItem[], paused: boolean) => {
      setQueue(q);
      setQueuePaused(paused);
      const finished = q.filter((j) => (j.convert || j.engine || j.benchmark || j.encodeBenchmark) && j.state === "done" && !modelJobsDone.current.has(j.id));
      if (!finished.length) return;
      finished.forEach((j) => modelJobsDone.current.add(j.id));
      const fresh = finished.filter((j) => j.convert);
      for (const j of finished.filter((j) => j.engine)) notify.push("ok", "Engine ready", j.name.replace(/^Engine: /, ""));
      for (const j of finished.filter((j) => j.benchmark)) notify.push("ok", j.name.replace(/^Benchmark: /, ""), `${j.detail} (frames per second through the model alone).`);
      for (const j of finished.filter((j) => j.encodeBenchmark)) notify.push("ok", j.name, `${j.detail} (frames per second through the encoder alone).`);
      if (finished.every((j) => j.encodeBenchmark)) return;
      api
        .models()
        .then((m) => {
          // A Model layer with no model chosen yet takes the new one.
          const known = new Set(modelsRef.current.models.map((x) => x.id));
          const added = m.models.find((x) => !known.has(x.id));
          setModels(m);
          if (!fresh.length) return;
          if (added)
            setProjectState((p) =>
              p && {
                ...p,
                groups: p.groups.map((g) => ({
                  ...g,
                  recipe: {
                    ...g.recipe,
                    video: {
                      ...g.recipe.video,
                      layers: g.recipe.video.layers.map((l) => (l.type === "model" && !l.model ? { ...l, model: added.id } : l)),
                    },
                  },
                })),
              },
            );
          const names = fresh.map((j) => j.name.replace(/^(Convert|Download): /, "")).join(", ");
          notify.push("ok", "Model added", `${names} ${fresh.length === 1 ? "is" : "are"} ready. Pick it in the Model layer.`);
        })
        .catch(() => undefined);
    },
    [notify],
  );

  const buildEngine = useCallback(
    (model: string, width: number, height: number, dynamic = false) =>
      api
        .buildEngine(model, width, height, dynamic)
        .then((r) => (r.queued ? undefined : notify.push("info", "Nothing to build", r.message)))
        .catch((e: ApiError) => notify.push("danger", "Could not queue the engine build", e.message)),
    [notify],
  );

  // No browser menu on right-click (it shows in browser mode). Our own menus open
  // where they make sense; text boxes keep the normal copy and paste menu.
  useEffect(() => {
    const block = (e: MouseEvent) => {
      if (!isTyping(e.target)) e.preventDefault();
    };
    document.addEventListener("contextmenu", block);
    return () => document.removeEventListener("contextmenu", block);
  }, []);

  const setProject = useCallback((fn: (p: Project) => Project) => setProjectState((p) => (p ? fn(p) : p)), []);

  const setSourcesChecked = useCallback(
    (ids: string[], on: boolean) =>
      setProject((p) => ({ ...p, sources: p.sources.map((s) => (ids.includes(s.id) ? { ...s, ticked: on } : s)) })),
    [setProject],
  );

  // Saves go one at a time, in order, so the core never applies an older change
  // after a newer one. Only the newest reply replaces the values on screen.
  const valuesRef = useRef(values);
  valuesRef.current = values;
  const saveChain = useRef<Promise<unknown>>(Promise.resolve());
  const saveSeq = useRef(0);
  // Settings > Tracks changed: files still where their layout started move to the new start; files
  // whose tracks were arranged by hand keep their arrangement.
  const refreshStarts = useCallback(() => {
    api
      .trackStarts()
      .then((r) => {
        setProjectState((p) => {
          if (!p) return p;
          const same = (a: TrackChoice[] | undefined, b: TrackChoice[] | undefined) => JSON.stringify(a ?? []) === JSON.stringify(b ?? []);
          const old = new Map(p.layouts.map((l) => [l.id, l.start]));
          const layoutOf = new Map(p.sources.map((s) => [s.id, s.layout]));
          const fresh = new Map<string, TrackChoice[]>();
          const sources = p.sources.map((s) => {
            const start = r.sources[s.id];
            if (!start) return s;
            if (!fresh.has(s.layout)) fresh.set(s.layout, start);
            return same(s.tracks, old.get(s.layout)) ? { ...s, tracks: start } : s;
          });
          // Not an edit of yours, so not a step to undo: the change is taken into the undo history too, so
          // undoing something else later never brings the old starting arrangement back.
          const h = history.current;
          const remap = (snap: string) => {
            const state = JSON.parse(snap) as { files?: Record<string, { tracks: TrackChoice[] }> };
            for (const [sid, f] of Object.entries(state.files ?? {})) {
              const layout = layoutOf.get(sid);
              if (layout && r.sources[sid] && same(f.tracks, old.get(layout))) f.tracks = r.sources[sid];
            }
            return JSON.stringify(state);
          };
          h.past = h.past.map(remap);
          h.future = h.future.map(remap);
          h.applying = true;
          return { ...p, sources, preferred: r.preferred, layouts: p.layouts.map((l) => ({ ...l, start: fresh.get(l.id) ?? l.start })) };
        });
      })
      .catch(() => undefined);
  }, []);
  const changeSetting = useCallback(
    (key: string, value: unknown) => {
      const previous = valuesRef.current[key];
      setValues((v) => ({ ...v, [key]: value })); // optimistic: appearance changes feel instant
      const seq = ++saveSeq.current;
      saveChain.current = saveChain.current
        .then(() => api.putSettings({ [key]: value }))
        .then((r) => {
          if (seq === saveSeq.current) setValues(r.values);
          if (key.startsWith("tracks.")) refreshStarts();
        })
        .catch((e: ApiError) => {
          // Undo just this change, unless something newer already replaced it.
          setValues((v) => (v[key] === value ? { ...v, [key]: previous } : v));
          notify.push("danger", "Could not save that setting", e.message);
        });
    },
    [notify, refreshStarts],
  );

  // A reassignment or import must be saved in one write. Keep the old keys
  // active until it succeeds, including when the settings file is read-only.
  const changeShortcuts = useCallback((changes: Record<string, string>) => {
    const save = saveChain.current.then(() => api.putSettings(changes)).then(({ values }) => {
      const saved = Object.fromEntries(Object.keys(changes).map((key) => [key, values[key]]));
      setValues((v) => ({ ...v, ...saved }));
    });
    saveChain.current = save.catch((e: ApiError) => notify.push("danger", "Could not save shortcuts", e.message));
    return saveChain.current;
  }, [notify]);

  const resetCategory = useCallback(
    (category: string) => {
      const seq = ++saveSeq.current;
      saveChain.current = saveChain.current
        .then(() => api.resetSettings(category))
        .then((r) => {
          if (seq === saveSeq.current) setValues(r.values);
          if (category === "tracks") refreshStarts();
          notify.push("ok", "Settings reset to their defaults");
        })
        .catch((e: ApiError) => notify.push("danger", "Could not reset", e.message));
    },
    [notify, refreshStarts],
  );

  const pickFolder = useCallback(
    async (title: string, start: string) => {
      try {
        return (await api.pickFolder(title, start)).path;
      } catch (e) {
        notify.push("warn", "Could not open a folder picker", (e as ApiError).message);
        return null;
      }
    },
    [notify],
  );

  const showProject = useCallback((p: Project, lines: LogLine[]) => {
    saves.current.saved = JSON.stringify(projectState(p));
    history.current = { past: [], future: [], last: "", applying: false };
    setRecipes(p.recipes);
    if (p.filterUpdates?.length)
      void api.filters().then((f) => {
        setFilters(f.filters);
        offerFilterUpdates.current(p.filterUpdates!, f.filters, valuesRef.current);
      });
    setProjectState(p);
    setLog(lines);
    const first = p.sources[0]?.id ?? "";
    setSelection({ ids: first ? [first] : [], focus: first, anchor: first });
  }, []);

  // The project file: saved a moment after each change, for opened folders (Settings > Storage > Project files).
  const saveWarned = useRef(false);

  // Preview Encode: on for this session only. Turning it on says first that the preview gets slower
  // (prompt "encode_preview", rule 16).
  const [encodePreview, setEncodePreview] = useState(false);
  const askEncodePreview = useCallback(
    (on: boolean) => {
      if (!on || String(valuesRef.current["prompts.encode_preview"] ?? "ask") === "on") {
        setEncodePreview(on);
        return;
      }
      setConfirm({
        title: "Preview the encode?",
        body: "Each frame the preview shows is then encoded with these settings and decoded back, so you see what the output will look like and roughly how big it will be. This makes the preview slower to respond: a second or two with HEVC, several with slow AV1 presets, more on large results. Scrubbing stays quick; the encoded frame follows once you stop.",
        action: "Turn it on",
        run: () => setEncodePreview(true),
        remember: { key: "prompts.encode_preview", yes: "on", no: "ask" },
      });
    },
    [],
  );
  const saveProject = useCallback(async (p: Project, closing = false) => {
    if (!p.path) return "";
    const state = projectState(p);
    const message = await saves.current.save(state, () => api.saveProject(state.groups, state.files));
    if (message && !closing && !saveWarned.current) {
      saveWarned.current = true;
      notify.push("warn", "The project is not being saved", message);
    }
    return message;
  }, [notify]);

  // The desktop shell keeps the page and server alive until we explicitly ask it to quit.
  const closing = useRef(false);
  const latestProject = useRef(project);
  const finishClose = useCallback(async (stopRunning: boolean, discard?: Project) => {
    if (closing.current) return;
    closing.current = true;
    try {
      await saveChain.current;
      let current = latestProject.current;
      while (current?.path && current !== discard && valuesRef.current["storage.project_files"] !== "off") {
        const message = await saveProject(current, true);
        if (current !== latestProject.current) {
          current = latestProject.current;
          continue;
        }
        if (message) {
          closing.current = false;
          const failed = current;
          notify.push("danger", "Could not save the project", message, {
            label: "Close without saving",
            run: () => void finishClose(stopRunning, failed),
          });
          return;
        }
        break;
      }
      if (!(await api.quit(stopRunning)).closing) {
        closing.current = false;
        setCloseAsk(true); // A job started while the project was being saved.
      }
    } catch (error) {
      closing.current = false;
      notify.push("danger", "Could not close", (error as Error).message);
    }
  }, [notify, saveProject]);

  useLayoutEffect(() => {
    latestProject.current = project;
    if (!project || !boot?.shell.native) return;
    const w = window as Window & { __amberkitAskClose?: (running: boolean) => void };
    w.__amberkitAskClose = (running) => {
      if (running) setCloseAsk(true);
      else void finishClose(false);
    };
    return () => { delete w.__amberkitAskClose; };
  }, [project, finishClose, boot?.shell.native]);

  const openPath = useCallback(
    async (path: string) => {
      // The last change to the open project is saved first, even if it came inside the autosave's wait.
      if (project?.path) await saveProject(project);
      return api
        .openProject(path)
        .then((r) => showProject(r.project, r.log))
        .catch((e: ApiError) => notify.push("danger", "Could not open that folder", e.message));
    },
    [showProject, notify, project, saveProject],
  );

  const openFolder = useCallback(async () => {
    const path = await pickFolder("Open a folder of videos", String(values["general.working_folder"] ?? ""));
    if (path) await openPath(path);
  }, [pickFolder, values, openPath]);

  const addFiles = useCallback(async () => {
    try {
      const { paths } = await api.pickFiles("Add videos", "videos", String(values["general.working_folder"] ?? ""));
      if (!paths.length) return;
      // The core only knows the window's choices once they are saved, which loose files never are: send them
      // first, or the reply would bring back the starting recipe, checkbox states and names.
      if (project?.path) await saveProject(project);
      else if (project) {
        const state = projectState(project);
        await api.saveProject(state.groups, state.files);
      }
      const r = await api.addFiles(paths);
      const known = new Set(project?.sources.map((s) => s.id) ?? []);
      const next = adoptArrangements(r.project, (s) => !known.has(s.id));
      saves.current.saved = JSON.stringify(projectState(r.project));
      setProjectState(next);
      setLog(r.log);
    } catch (e) {
      notify.push("danger", "Could not add those files", (e as ApiError).message);
    }
  }, [values, notify, project, saveProject]);

  const addModel = useCallback(async (): Promise<string | null> => {
    try {
      const { paths } = await api.pickFiles("Add a model (.onnx)", "models");
      if (!paths.length) return null;
      const r = await api.addModel(paths[0]);
      setModels(r);
      if (!r.added) {
        const name = paths[0].split(/[\\/]/).pop();
        notify.push("info", `Converting ${name} to ONNX`, "It is in the queue, and appears in the model list when it is done. This takes a few seconds.");
        return null;
      }
      notify.push("ok", `Added the model “${r.added.name}”`, `${r.added.scale}× · ${r.added.precision}. Its engine is built the first time a job uses it.`);
      return r.added.id;
    } catch (e) {
      notify.push("danger", "Could not add that model", (e as ApiError).message);
      return null;
    }
  }, [notify]);

  const openThemes = useCallback(() => {
    api
      .reveal("themes")
      .then((r) => !r.opened && notify.push("info", "Your themes folder", r.path))
      .catch((e: ApiError) => notify.push("danger", "Could not open the themes folder", e.message));
  }, [notify]);

  const newTheme = useCallback(() => {
    const base = String(values["appearance.theme"] ?? "amber");
    api
      .newTheme(base)
      .then((r) => {
        setThemes(r.themes);
        changeSetting("appearance.theme", r.created.id);
        notify.push(
          "ok",
          `Created the theme “${r.created.name}”`,
          "Change its colors in the file, then reopen Settings to see them.",
          { label: "Open themes folder", run: openThemes },
        );
      })
      .catch((e: ApiError) => notify.push("danger", "Could not create a theme", e.message));
  }, [values, changeSetting, notify, openThemes]);

  useEffect(() => {
    if (!project?.path) return;
    const t = window.setTimeout(() => void saveProject(project), 700);
    // A regular browser tab has no native close handshake. Keep its best-effort fallback.
    if (boot?.shell.native) return () => window.clearTimeout(t);
    const flush = () => {
      const state = projectState(project);
      if (JSON.stringify(state) !== saves.current.saved) void api.saveProject(state.groups, state.files, true).catch(() => undefined);
    };
    window.addEventListener("pagehide", flush);
    return () => {
      window.clearTimeout(t);
      window.removeEventListener("pagehide", flush);
    };
  }, [project, saveProject, boot?.shell.native]);

  // ---------------------------------------------------------------- undo and redo

  useEffect(() => {
    if (!project) return;
    const h = history.current;
    const now = undoState(project);
    if (now === h.last) {
      h.applying = false; // an undo that changed nothing must not swallow the next edit
      return;
    }
    if (!h.last || h.applying) {
      h.last = now;
      h.applying = false;
      return;
    }
    if (h.burst === undefined) h.past.push(h.last);
    else window.clearTimeout(h.burst);
    h.burst = window.setTimeout(() => (h.burst = undefined), 600);
    if (h.past.length > 200) h.past.shift();
    h.future = [];
    h.last = now;
  }, [project]);

  const step = useCallback(
    (back: boolean) => {
      const h = history.current;
      const from = back ? h.past : h.future;
      const target = from.pop();
      if (!target) {
        notify.push("info", back ? "Nothing to undo" : "Nothing to redo", "Undo covers changes to recipes, groups, trims, tracks and names.");
        return;
      }
      (back ? h.future : h.past).push(h.last);
      if (h.burst !== undefined) window.clearTimeout(h.burst);
      h.burst = undefined;
      h.applying = true;
      const { groups, membership, trims, files } = JSON.parse(target) as {
        groups: Project["groups"];
        membership: Record<string, string>;
        trims?: Record<string, [number, number] | null>;
        files?: Record<string, { tracks: TrackChoice[]; name: string | null; title: string | null }>;
      };
      // A file never points at a group that no longer exists, or Start would leave it out.
      const ids = new Set(groups.map((g) => g.id));
      setProject((p) => ({
        ...p,
        groups,
        sources: p.sources.map((s) => {
          const group = membership[s.id] ?? s.group;
          const trim = trims && s.id in trims ? (trims[s.id] ?? undefined) : s.trim;
          const f = files?.[s.id];
          const named = f ? { tracks: f.tracks, outName: f.name ?? undefined, outTitle: f.title ?? undefined } : {};
          return { ...s, group: ids.has(group) ? group : groups[0].id, trim, ...named };
        }),
      }));
    },
    [setProject, notify],
  );

  // ---------------------------------------------------------------- recipes and encoder profiles

  const setGroupRecipe = useCallback(
    (groupId: string, fn: (r: Recipe) => Recipe) =>
      setProject((p) => ({ ...p, groups: p.groups.map((g) => (g.id === groupId ? { ...g, recipe: fn(g.recipe) } : g)) })),
    [setProject],
  );
  const groupRecipe = useCallback((groupId: string) => project?.groups.find((g) => g.id === groupId)?.recipe, [project]);

  const loadRecipe = useCallback(
    (groupId: string, id: string) => {
      const current = groupRecipe(groupId);
      const load = () =>
        api
          .loadRecipe(id)
          .then((r) => setGroupRecipe(groupId, () => r.recipe))
          .catch((e: ApiError) => notify.push("danger", "Could not load that recipe", e.message));
      const entry = recipes.find((r) => r.id === id);
      if (current && isChanged(current, recipes))
        setConfirm({
          title: "Replace your changes?",
          body: `The recipe in use, ${current.name}, has changes that are not saved. Loading ${entry?.name ?? "another recipe"} replaces them.`,
          action: "Load it anyway",
          run: load,
        });
      else void load();
    },
    [groupRecipe, setGroupRecipe, recipes, notify],
  );

  const saveRecipe = useCallback(
    (groupId: string, saveAs: boolean) => {
      const recipe = groupRecipe(groupId);
      if (!recipe) return;
      const saved = savedOf(recipe, recipes);
      const done = (r: { recipe: Recipe; recipes: RecipeEntry[] }) => {
        setRecipes(r.recipes);
        setGroupRecipe(groupId, () => r.recipe);
        notify.push("ok", `Saved the recipe “${r.recipe.name}”`);
      };
      if (!saveAs && saved && !saved.builtin) {
        api.saveRecipe(recipe, saved.name, saved.id).then(done).catch((e: ApiError) => notify.push("danger", "Could not save the recipe", e.message));
        return;
      }
      setNameAsk({
        title: saveAs ? "Save the recipe as a new one" : "Save the recipe",
        initial: saved?.builtin ? `${recipe.name} (mine)` : recipe.name,
        description: recipe.description ?? "",
        note: saved?.builtin ? "Built-in recipes stay as they are; this saves your own copy, in your recipes folder." : undefined,
        submit: (name, description) =>
          api
            .saveRecipe({ ...recipe, description }, name)
            .then((r) => (done(r), true))
            .catch((e: ApiError) => (notify.push("danger", "Could not save the recipe", e.message), false)),
      });
    },
    [groupRecipe, setGroupRecipe, recipes, notify],
  );

  const deleteRecipe = useCallback(
    (entry: RecipeEntry) =>
      setConfirm({
        title: "Delete this recipe?",
        body: `${entry.name} is removed from your recipes folder. Projects using it keep their own copy.`,
        action: "Delete",
        danger: true,
        run: () =>
          api
            .deleteRecipe(entry.id)
            .then((r) => setRecipes(r.recipes))
            .catch((e: ApiError) => notify.push("danger", "Could not delete the recipe", e.message)),
      }),
    [notify],
  );

  const importFile = useCallback(
    async (kind: "recipe" | "profile" | "filter") => {
      try {
        const { paths } = await api.pickFiles(kind === "recipe" ? "Import a recipe" : kind === "filter" ? "Import a VS filter" : "Import an encoder profile", "toml");
        if (!paths.length) return;
        if (kind === "filter") {
          const r = await api.importFilter(paths[0]);
          setFilters(r.filters);
          notify.push("ok", `Imported the VS filter “${r.imported}”`, "A filter is a script: it runs with your permissions. Read it in the script editor before using it.");
        } else if (kind === "recipe") {
          const r = await api.importRecipe(paths[0]);
          setRecipes(r.recipes);
          notify.push("ok", `Imported the recipe “${r.imported}”`);
        } else {
          const r = await api.importProfile(paths[0]);
          setProfiles(r.profiles);
          notify.push("ok", `Imported the encoder profile “${r.imported}”`);
        }
      } catch (e) {
        notify.push("danger", "Could not import that file", (e as ApiError).message);
      }
    },
    [notify],
  );

  const applyProfile = useCallback(
    (groupId: string, id: string) => {
      const profile = profiles.find((p) => p.id === id);
      if (profile) setGroupRecipe(groupId, (r) => ({ ...r, encode: { ...profile.encode, enabled: r.encode.enabled } }));
    },
    [profiles, setGroupRecipe],
  );

  const saveProfile = useCallback(
    (groupId: string) => {
      const recipe = groupRecipe(groupId);
      if (!recipe) return;
      setNameAsk({
        title: "Save these encode settings as a profile",
        initial: recipe.encode.mode === "simple" ? `${recipe.encode.title} · ${recipe.encode.summary}` : "My encoder settings",
        description: "",
        submit: (name, description) =>
          api
            .saveProfile(recipe.encode, name, description)
            .then((r) => {
              setProfiles(r.profiles);
              notify.push("ok", `Saved the encoder profile “${name}”`);
              return true;
            })
            .catch((e: ApiError) => (notify.push("danger", "Could not save the profile", e.message), false)),
      });
    },
    [groupRecipe, notify],
  );

  const deleteProfile = useCallback(
    (entry: Profile) =>
      setConfirm({
        title: "Delete this encoder profile?",
        body: `${entry.name} is removed from your profiles folder. Recipes that used it keep their settings.`,
        action: "Delete",
        danger: true,
        run: () =>
          api
            .deleteProfile(entry.id)
            .then((r) => setProfiles(r.profiles))
            .catch((e: ApiError) => notify.push("danger", "Could not delete the profile", e.message)),
      }),
    [notify],
  );

  const reveal = useCallback(
    (target: "recipes" | "profiles" | "filters") =>
      api
        .reveal(target)
        .then((r) => !r.opened && notify.push("info", "The folder is", r.path))
        .catch((e: ApiError) => notify.push("danger", "Could not open the folder", e.message)),
    [notify],
  );

  // ---------------------------------------------------------------- VS filters

  // Filter layers whose saved filter has a newer version: "filter_updated" in Settings > Prompts.
  const offerFilterUpdates = useRef<(updates: FilterUpdate[], list: FilterEntry[], v: Values) => void>(() => undefined);
  offerFilterUpdates.current = (updates, list, v) => {
    const apply = (take: boolean) =>
      setProject((p) => ({
        ...p,
        groups: p.groups.map((g) => ({
          ...g,
          recipe: {
            ...g.recipe,
            video: {
              ...g.recipe.video,
              layers: g.recipe.video.layers.map((l) => {
                const u = updates.find((x) => x.group === g.id && x.layer === l.id);
                const fresh = u && list.find((f) => f.id === u.filter);
                if (!u || !fresh) return l;
                return take ? takeNewVersion(l, fresh.layer) : { ...l, declined: u.version };
              }),
            },
          },
        })),
      }));
    const standing = String(v["prompts.filter_updated"] ?? "ask");
    if (standing === "import") return apply(true);
    if (standing === "keep") return apply(false);
    const names = [...new Set(updates.map((u) => u.name))];
    setConfirm({
      title: names.length === 1 ? "A VS filter was updated" : "VS filters were updated",
      body:
        names.length === 1
          ? `The ${names[0]} filter has been updated in another project. Do you want to import the new version?`
          : `${names.join(", ")} have been updated in another project. Do you want to import the new versions?`,
      action: "Import the new version",
      run: () => apply(true),
      other: { label: "Keep this one", run: () => apply(false) },
      remember: { key: "prompts.filter_updated", yes: "import", no: "keep" },
    });
  };

  const saveFilter = useCallback(
    (groupId: string, layerId: string, update: boolean) => {
      const layer = groupRecipe(groupId)?.video.layers.find((l) => l.id === layerId);
      if (!layer) return;
      const saved = filters.find((f) => f.id === layer.filter);
      const done = (r: { layer: Layer; waiting: number; filters: FilterEntry[] }, name: string) => {
        setFilters(r.filters);
        setGroupRecipe(groupId, (rec) => ({
          ...rec,
          video: { ...rec.video, layers: rec.video.layers.map((l) => (l.id === layerId ? takeNewVersion(l, r.layer) : l)) },
        }));
        notify.push("ok", `Saved the VS filter “${name}”`, update ? `Now version ${r.layer.version}.` : "It is in Add layer, under its category.");
        if (!r.waiting) return;
        const runUpdate = () =>
          api
            .updateQueuedFilter(r.layer.filter ?? "")
            .then((u) => notify.push("ok", `${u.updated} waiting job${u.updated === 1 ? "" : "s"} updated`))
            .catch((e: ApiError) => notify.push("danger", "Could not update the queue", e.message));
        const standing = String(valuesRef.current["prompts.queue_uses_edit"] ?? "ask");
        if (standing === "update") runUpdate();
        else if (standing === "ask")
          setConfirm({
            title: "Update the waiting jobs?",
            body: `${r.waiting} item${r.waiting === 1 ? "" : "s"} in your queue use${r.waiting === 1 ? "s" : ""} the ${name} filter. Want them to use the new version as well? Jobs already running are not changed.`,
            action: "Update them",
            run: runUpdate,
            other: { label: "Leave them", run: () => undefined },
            remember: { key: "prompts.queue_uses_edit", yes: "update", no: "leave" },
          });
      };
      if (update && saved && !saved.builtin) {
        api
          .saveFilter(layer, saved.name, saved.category, saved.description, saved.id)
          .then((r) => done(r, saved.name))
          .catch((e: ApiError) => notify.push("danger", "Could not save the filter", e.message));
        return;
      }
      setNameAsk({
        title: "Save as a new VS filter",
        initial: saved?.builtin ? `${layer.title} (mine)` : layer.title,
        description: layer.help && layer.filter ? layer.help : "",
        note: `It is saved in your filters folder, under the category ${layer.category || "Custom"}, and appears in Add layer.`,
        submit: (name, description) =>
          api
            .saveFilter({ ...layer, title: name }, name, layer.category || "Custom", description)
            .then((r) => (done(r, name), true))
            .catch((e: ApiError) => (notify.push("danger", "Could not save the filter", e.message), false)),
      });
    },
    [groupRecipe, setGroupRecipe, filters, notify],
  );

  const deleteFilter = useCallback(
    (entry: FilterEntry) =>
      setConfirm({
        title: "Delete this VS filter?",
        body: `${entry.name} is removed from your filters folder. Recipes using it keep their own copy.`,
        action: "Delete",
        danger: true,
        run: () =>
          api
            .deleteFilter(entry.id)
            .then((r) => setFilters(r.filters))
            .catch((e: ApiError) => notify.push("danger", "Could not delete the filter", e.message)),
      }),
    [notify],
  );

  // Rename (and describe) one of the user's own recipes, VS filters, encoder profiles or models.
  const rename = useCallback(
    (kind: "recipe" | "filter" | "profile" | "model", item: { id: string; name: string; description?: string }) =>
      setNameAsk({
        title: `Rename the ${kind === "filter" ? "VS filter" : kind === "profile" ? "encoder profile" : kind}`,
        initial: item.name,
        description: item.description ?? "",
        note: kind === "model" ? "Recipes keep finding it, and its engines stay valid: only the name and description change." : undefined,
        submit: (name, description) =>
          api
            .rename(kind, item.id, name, description)
            .then((r) => {
              if (kind === "recipe") setRecipes(r.recipes as RecipeEntry[]);
              else if (kind === "filter") setFilters(r.filters as FilterEntry[]);
              else if (kind === "profile") setProfiles(r.profiles as Profile[]);
              else setModels(r as unknown as ModelsInfo);
              notify.push("ok", `Renamed to “${name}”`);
              return true;
            })
            .catch((e: ApiError) => (notify.push("danger", "Could not rename it", e.message), false)),
      }),
    [notify],
  );

  /** The group whose recipe the recipe panel shows: the focused file's. */
  const focusGroup = useMemo(() => {
    const src = project?.sources.find((s) => s.id === selection.focus);
    return src?.group ?? project?.groups[0]?.id ?? "A";
  }, [project, selection.focus]);

  // A source's status comes from its latest job in the queue.
  const shown = useMemo(() => {
    if (!project) return null;
    const latest: Record<string, QueueItem> = {};
    for (const q of queue) if (q.source) latest[q.source] = q;
    return {
      ...project,
      queue,
      log,
      sources: project.sources.map((s) => {
        const q = latest[s.id];
        if (!q || q.state === "cancelled") return s;
        return { ...s, status: q.state, progress: q.progress };
      }),
    };
  }, [project, queue, log]);

  const startable = useMemo(
    // Files done before are started again too: the core skips an output that is up to date, and otherwise takes
    // the lightest way to the changed one (core/outputs.py). Only files waiting or running are left alone.
    () => (shown ? shown.sources.filter((s) => s.ticked && !["running", "queued"].includes(s.status) && s.size?.[0]) : []),
    [shown],
  );
  const jobs = startable.length;

  // Files Start left out, with the reason: one file says it outright; several are grouped by reason.
  const tellSkipped = useCallback(
    (skipped: Skipped[]) => {
      if (!skipped.length) return;
      if (skipped.length === 1) {
        notify.push("info", `${skipped[0].file}: not started`, skipped[0].why);
        return;
      }
      const byWhy = new Map<string, string[]>();
      for (const s of skipped) byWhy.set(s.why, [...(byWhy.get(s.why) ?? []), s.file]);
      const lines = [...byWhy].map(([why, files]) => `${files.length > 3 ? `${files.slice(0, 3).join(", ")} and ${files.length - 3} more` : files.join(", ")}: ${why}`);
      notify.push("info", `${skipped.length} files not started`, lines.join("\n"));
    },
    [notify],
  );

  const runStart = useCallback(
    (batches: StartBatch[], existing: ExistingAnswer) =>
      api
        .start(batches, existing)
        .then((r) => {
          // The queue itself arrives over the event connection, which is always newest; a reply
          // can be older than an event that overtook it.
          tellSkipped(r.skipped);
        })
        .catch((e: ApiError) => notify.push("danger", "Could not start", e.message)),
    [notify, tellSkipped],
  );

  // Start validates all checked files together, using each group's own recipe.
  const start = useCallback(async () => {
    if (!shown) return;
    if (!startable.length) {
      notify.push("info", "Nothing to start", shown.sources.length ? "Check the boxes next to the files you want to process. Files already in the queue will stay there." : "Open a folder of videos first.");
      return;
    }
    const batches: StartBatch[] = shown.groups
      .map((group) => {
        const files = startable.filter((s) => s.group === group.id);
        return { sources: files.map((s) => s.id), recipe: group.recipe, names: namesOf(files, shown.layouts) };
      })
      .filter((b) => b.sources.length);
    try {
      const check = await api.checkStart(batches);
      const fatal = check.errors.filter((e) => !e.file);
      // Stop only when no file can go: one file can have several errors.
      const badFiles = new Set(check.errors.map((e) => e.file)).size;
      if (fatal.length || badFiles >= check.jobs) {
        notify.push("danger", "Cannot start", (fatal.length ? fatal : check.errors).map((e) => (e.file ? `${e.file}: ${e.message}` : e.message)).join("\n"));
        return;
      }
      // Standing answers from Settings (rule 16): Defaults first, then a remembered prompt answer.
      const standing = String(values["defaults.existing_output"] ?? "ask");
      const remembered = String(values["prompts.output_exists"] ?? "ask");
      const existing = (standing !== "ask" ? standing : remembered !== "ask" ? remembered : "") as ExistingAnswer | "";
      const ask = {
        timing: values["prompts.variable_frame_rate"] !== "continue",
        lose: values["prompts.would_lose"] !== "continue",
        existing: !existing,
        engines: values["prompts.engine_build"] !== "build",
        inPlace: values["prompts.edit_in_place"] !== "continue",
      };
      const needed =
        check.errors.length > 0 ||
        (ask.timing && check.timingWarnings.length > 0) ||
        (ask.lose && check.warnings.length > 0) ||
        (ask.existing && check.existing.length > 0) ||
        (ask.engines && check.engines.length > 0) ||
        (ask.inPlace && (check.inPlace?.length ?? 0) > 0);
      if (needed) setStartCheck({ check, batches, ask, existing: existing || "skip" });
      else await runStart(batches, existing || "overwrite");
    } catch (e) {
      notify.push("danger", "Could not start", (e as ApiError).message);
    }
  }, [shown, startable, values, notify, runStart]);

  const confirmStart = useCallback(
    (answer: ExistingAnswer, remember: boolean) => {
      if (!startCheck) return;
      const { check, ask, batches } = startCheck;
      const existing = ask.existing ? answer : startCheck.existing;
      setStartCheck(null);
      if (remember) {
        if (ask.timing && check.timingWarnings.length) changeSetting("prompts.variable_frame_rate", "continue");
        if (ask.lose && check.warnings.length) changeSetting("prompts.would_lose", "continue");
        if (ask.existing && check.existing.length) changeSetting("prompts.output_exists", answer);
        if (ask.engines && check.engines.length) changeSetting("prompts.engine_build", "build");
        if (ask.inPlace && check.inPlace?.length) changeSetting("prompts.edit_in_place", "continue");
      }
      void runStart(batches, existing);
    },
    [startCheck, runStart, changeSetting],
  );

  // ---------------------------------------------------------------- groups

  /** Groups with no files left disappear; one group always stays. */
  const pruneGroups = (p: Project): Project => {
    const used = new Set(p.sources.map((s) => s.group));
    const groups = p.groups.filter((g) => used.has(g.id));
    return { ...p, groups: groups.length ? groups : p.groups.slice(0, 1) };
  };

  // Unlink: the files get a new group, starting as a copy of the recipe of the group they left (decision 19).
  const unlink = useCallback(
    (ids: string[]) =>
      setProject((p) => {
        const from = p.sources.find((s) => s.id === selection.focus && ids.includes(s.id)) ?? p.sources.find((s) => ids.includes(s.id));
        const source = p.groups.find((g) => g.id === from?.group) ?? p.groups[0];
        const taken = new Set(p.groups.map((g) => g.id));
        const id = "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").find((c) => !taken.has(c)) ?? `G${p.groups.length + 1}`;
        const kinds = ["video", "encode", "tracks"] as const;
        const group = { id, kind: kinds[p.groups.length % kinds.length], recipe: JSON.parse(JSON.stringify(source.recipe)) as Recipe };
        notify.push("ok", `${ids.length === 1 ? "The file is" : `${ids.length} files are`} now in group ${id}`, "It starts as a copy of the recipe it left. Changes to it affect this group only.");
        return pruneGroups({ ...p, groups: [...p.groups, group], sources: p.sources.map((s) => (ids.includes(s.id) ? { ...s, group: id } : s)) });
      }),
    [setProject, selection.focus, notify],
  );

  // Moved into a group that already has files with the same tracks, a file takes their arrangement, so a
  // layout in a group always means one arrangement.
  const moveToGroup = useCallback(
    (ids: string[], groupId: string) =>
      setProject((p) =>
        pruneGroups({
          ...p,
          sources: p.sources.map((s) => {
            if (!ids.includes(s.id)) return s;
            const like = p.sources.find((x) => x.group === groupId && x.layout === s.layout && !ids.includes(x.id));
            return { ...s, group: groupId, tracks: like ? like.tracks : s.tracks };
          }),
        }),
      ),
    [setProject],
  );

  const removeSources = useCallback(
    (ids: string[]) => {
      if (!ids.length) return;
      api.removeSources(ids).catch(() => undefined);
      setProject((p) => pruneGroups({ ...p, sources: p.sources.filter((s) => !ids.includes(s.id)) }));
      setSelection((sel) => {
        const left = project?.sources.filter((s) => !ids.includes(s.id)) ?? [];
        const focus = left[0]?.id ?? "";
        return sel.ids.some((id) => ids.includes(id)) ? { ids: focus ? [focus] : [], focus, anchor: focus } : sel;
      });
      notify.push("info", `Removed ${ids.length === 1 ? "1 file" : `${ids.length} files`} from the project`, "The files themselves are untouched. Add files or a folder brings them back.");
    },
    [setProject, project, notify],
  );

  // F5: read the open folder again, picking up new, renamed and removed files. The recipe, checkbox states and
  // typed names of files still there are kept.
  const rescan = useCallback(async () => {
    const old = project;
    if (!old?.path) {
      notify.push("info", "No folder to rescan", "Rescan reads an opened folder again. Loose files are not rescanned.");
      return;
    }
    try {
      await saveProject(old);
      let r = await api.openProject(old.path);
      // Files added from other folders are not in the folder's listing: add them again (ones that are gone
      // from the disk are skipped by the core).
      const listed = new Set(r.project.sources.map((s) => s.path ?? s.name));
      const extra = old.sources.map((s) => s.path ?? "").filter((p) => p && !listed.has(p));
      if (extra.length) r = await api.addFiles(extra);
      const before = new Map(old.sources.map((s) => [s.path ?? s.name, s]));
      // The window's groups stay as they are (the project file may be off, or not writable), and each file
      // that is still there stays in its group.
      const groups = old.groups;
      const groupIds = new Set(groups.map((g) => g.id));
      // A file's track arrangement carries over while its tracks are the same ones.
      const sameTracks = (a: TrackChoice[], b: TrackChoice[]) => a.map((c) => c.id).sort().join() === b.map((c) => c.id).sort().join();
      const sources = r.project.sources.map((s) => {
        const was = before.get(s.path ?? s.name);
        return was
          ? {
              ...s,
              ticked: s.ticked && was.ticked,
              outName: was.outName,
              outTitle: was.outTitle,
              group: groupIds.has(was.group) ? was.group : groups[0].id,
              tracks: sameTracks(was.tracks ?? [], s.tracks ?? []) ? was.tracks : s.tracks,
            }
          : { ...s, group: groupIds.has(s.group) ? s.group : groups[0].id };
      });
      const layouts = r.project.layouts;
      // Files have new ids now, so earlier undo steps would point at nothing.
      history.current = { past: [], future: [], last: "", applying: false };
      setProjectState(adoptArrangements({ ...r.project, sources, groups, layouts }, (s) => !before.has(s.path ?? s.name)));
      setLog(r.log);
      // Keep the selection on the same files, under their new ids.
      const idOf = new Map(sources.map((s) => [s.path ?? s.name, s.id]));
      const pathOf = (id: string) => old.sources.find((s) => s.id === id)?.path;
      const ids = selection.ids.map((id) => idOf.get(pathOf(id) ?? "")).filter((x): x is string => !!x);
      const focus = idOf.get(pathOf(selection.focus) ?? "") ?? ids[0] ?? sources[0]?.id ?? "";
      setSelection({ ids: ids.length ? ids : focus ? [focus] : [], focus, anchor: focus });
    } catch (e) {
      notify.push("danger", "Could not refresh the folder", (e as ApiError).message);
    }
  }, [project, selection, notify, saveProject]);

  const jobAction = useCallback(
    (action: "cancel" | "remove" | "clear" | "show" | "rerun" | "pause" | "resume", job?: QueueItem) => {
      const done = () => undefined; // the change arrives over the event connection
      const fail = (e: ApiError) => notify.push("danger", "Could not do that", e.message);
      if (action === "cancel" && job) api.cancelJob(job.id).then(done).catch(fail);
      else if (action === "remove" && job) api.removeJob(job.id).then(done).catch(fail);
      else if (action === "clear") api.clearFinished().then(done).catch(fail);
      else if (action === "pause" || action === "resume") api.pauseQueue(action === "pause").then(done).catch(fail);
      else if (action === "rerun" && job) {
        const rerun = (accepted: boolean) => api.rerunJob(job.id, accepted).then((r) => {
          if (!r.timingWarning) return tellSkipped(r.skipped);
          setConfirm({
            title: "Run this job again?",
            body: r.timingWarning,
            action: "Run again",
            run: () => void rerun(true),
            remember: { key: "prompts.variable_frame_rate", yes: "continue", no: "ask" },
          });
        }).catch(fail);
        void rerun(false);
      }
      else if (action === "show" && job?.output)
        api
          .showFile(job.output)
          .then((r) => !r.opened && notify.push("info", "The output is in", r.path))
          .catch(fail);
    },
    [notify, tellSkipped],
  );

  const shortcuts = useMemo(() => bindings(boot?.schema.shortcuts ?? [], values), [boot, values]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // A card, menu or field that already used the key keeps it.
      if (e.defaultPrevented) return;
      const sc = findShortcut(e, shortcuts.actions);
      if (!sc) return;
      if (e.target instanceof Element && e.target.closest('.small-dialog, [role="menu"]')) return;
      const modified = e.ctrlKey || e.metaKey || e.altKey || /^F\d+$/.test(e.key);
      // Plain keys belong to whatever control has focus: Space presses a focused
      // button or switch, arrows move a slider, and so on.
      // A plain button only uses Space and Enter, so after clicking one (a step arrow, In, Out) the arrows
      // still step frames.
      const plainButton = e.target instanceof HTMLElement && e.target.tagName === "BUTTON" && !e.target.getAttribute("role");
      const keys = plainButton ? BUTTON_KEYS : CONTROL_KEYS;
      if (!modified && (isTyping(e.target) || (isControl(e.target) && keys.has(e.key)))) return;
      if (settingsOpen && sc.id !== "settings") return;
      if (isTextEntry(e.target) && (textEditingKey(e) || sc.id === "undo" || sc.id === "redo")) return;
      // Holding the recorded key must not close Settings or start another job.
      if (e.repeat && !/^(frame_|second_|zoom_|layer_|undo$|redo$)/.test(sc.id)) {
        e.preventDefault();
        return;
      }
      e.preventDefault();
      if (sc.id === "settings") setSettingsOpen((o) => !o);
      else if (sc.id === "section_work") setSection("work");
      else if (sc.id === "section_library") setSection("library");
      else if (sc.id === "open_folder") void openFolder();
      else if (sc.id === "start_queue") void start();
      else if (sc.id === "rescan") void rescan();
      else if (sc.id === "save_recipe" && section === "work") saveRecipe(focusGroup, false);
      else if (sc.id === "remove_selected" && section === "work") removeSources(selection.ids);
      else if (sc.id === "undo") step(true);
      else if (sc.id === "redo") step(false);
      else if (VIEW_SHORTCUTS.has(sc.id)) window.dispatchEvent(new CustomEvent("amberkit:shortcut", { detail: sc.id }));
      else if (sc.id === "toggle_sources" && section === "work" && project) {
        const chosen = project.sources.filter((s) => selection.ids.includes(s.id));
        setSourcesChecked(selection.ids, !chosen.every((s) => s.ticked));
      }
      else notify.notWired(`${sc.label} (${sc.keys})`);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [shortcuts, settingsOpen, openFolder, start, rescan, notify, section, project, selection, setSourcesChecked, saveRecipe, focusGroup, removeSources, step]);

  const defaultCompare = useMemo(() => (values["preview.compare_mode"] as CompareMode) ?? "split", [values]);

  if (fatal) {
    return (
      <div className="fatal">
        <CircleAlert size={22} />
        <h1>Amberkit could not start its interface</h1>
        <p>{fatal}</p>
      </div>
    );
  }
  if (!boot || !shown) return null;

  return (
    <ProgressProvider enabled onConnection={onConnection} onQueue={onQueue} onLog={onLog} onWhenDone={onWhenDone}>
    <ShortcutContext.Provider value={shortcuts}>
    <div className="app">
      <TopBar section={section} onSection={setSection} onOpenFolder={openFolder} onSettings={() => setSettingsOpen(true)} onStart={start} jobs={jobs} />
      {!connected && everConnected.current && (
        <div className="msg msg-warn conn">
          <Unplug size={14} /> Lost contact with the Amberkit core. Reconnecting…
        </div>
      )}
      <main className="main">
        {section === "work" && (
          <WorkView
            project={shown}
            setProject={setProject}
            defaultCompare={defaultCompare}
            onOpenFolder={openFolder}
            onAddFiles={addFiles}
            onRescan={rescan}
            models={models}
            onAddModel={addModel}
            onBuildEngine={buildEngine}
            runtime={runtime}
            onJob={jobAction}
            showCommands={values["advanced.show_commands"] === true}
            titleService={String(values["metadata.title_service"] ?? "none")}
            foldLanguages={{ audio: values["tracks.audio_hide_others"] === true, subtitles: values["tracks.subtitle_hide_others"] === true }}
            selection={selection}
            onSelection={setSelection}
            onCheck={setSourcesChecked}
            encoders={boot.encoders}
            audio={boot.audio}
            languages={boot.languages ?? []}
            showEncodeRules={values["advanced.encode_rules"] !== false}
            onEncodeRulesSeen={() => changeSetting("advanced.encode_rules", false)}
            recipes={recipes}
            profiles={profiles}
            onLoadRecipe={loadRecipe}
            onSaveRecipe={saveRecipe}
            onImportRecipe={() => void importFile("recipe")}
            onOpenRecipes={() => reveal("recipes")}
            onApplyProfile={applyProfile}
            onSaveProfile={saveProfile}
            filters={filters}
            onSaveFilter={saveFilter}
            onUnlink={unlink}
            onMoveToGroup={moveToGroup}
            onRemove={removeSources}
            queuePaused={queuePaused}
            encodePreview={encodePreview}
            onEncodePreview={askEncodePreview}
            native={boot.shell.native}
          />
        )}
        {section === "library" && (
          <LibraryView
            recipes={recipes}
            profiles={profiles}
            onUseRecipe={(id) => {
              loadRecipe(focusGroup, id);
              setSection("work");
            }}
            onRename={rename}
            onDeleteRecipe={deleteRecipe}
            onDuplicateRecipe={(entry) =>
              api
                .loadRecipe(entry.id)
                .then((r) => api.saveRecipe(r.recipe, `${entry.name} (copy)`))
                .then((r) => (setRecipes(r.recipes), notify.push("ok", `Saved “${r.recipe.name}”`)))
                .catch((e: ApiError) => notify.push("danger", "Could not duplicate the recipe", e.message))
            }
            onUseProfile={(id) => {
              applyProfile(focusGroup, id);
              setSection("work");
              showPart({ part: "encode" });
              notify.push("ok", "Encoder profile loaded", "The recipe's Encode part now uses it.");
            }}
            onDeleteProfile={deleteProfile}
            filters={filters}
            onAddFilter={(f) => {
              const id = `filter-${Date.now().toString(36)}`;
              setGroupRecipe(focusGroup, (r) => ({
                ...r,
                video: { ...r.video, enabled: true, layers: [...r.video.layers, { ...f.layer, id, settings: f.layer.settings.map((s) => ({ ...s })) }] },
              }));
              setSection("work");
              showPart({ part: "video", id });
              notify.push("ok", `Added ${f.name} to the recipe`, "It is the last video layer. Drag it to change the order.");
            }}
            onDuplicateFilter={(f) =>
              api
                .saveFilter(f.layer, `${f.name} (copy)`, f.category, f.description)
                .then((r) => (setFilters(r.filters), notify.push("ok", `Saved “${f.name} (copy)”`, "Edit it from a recipe: add it as a layer, then double-click the layer.")))
                .catch((e: ApiError) => notify.push("danger", "Could not duplicate the filter", e.message))
            }
            onDeleteFilter={deleteFilter}
            onImport={(kind) => void importFile(kind)}
            onOpenFolder={reveal}
            models={models}
            onModels={setModels}
            onAddModel={addModel}
            onBuildEngine={buildEngine}
            queue={queue}
            sizes={[...new Set(shown.sources.filter((s) => s.size?.[0]).map((s) => `${s.size![0]}×${s.size![1]}`))]} onOpenModels={() => api.reveal("models").then((r) => !r.opened && notify.push("info", "Your models folder", r.path)).catch(() => undefined)}
            onOpenEngines={() => api.reveal("engines").then((r) => !r.opened && notify.push("info", "Your engines folder", r.path)).catch(() => undefined)} />
        )}
      </main>
      {closeAsk && (
        <Dialog
          title="A job is running"
          icon={<TriangleAlert size={17} className="warn-text" />}
          onClose={() => setCloseAsk(false)}
          actions={
            <>
              <button className="btn primary" onClick={() => setCloseAsk(false)}>
                Keep working
              </button>
              <button
                className="btn danger"
                onClick={() => {
                  setCloseAsk(false);
                  void finishClose(true);
                }}
              >
                Stop it and close
              </button>
            </>
          }
        >
          <p>
            <strong>{queue.find((q) => q.state === "running")?.name ?? "A job"}</strong> is still running. Closing Amberkit stops it, and its unfinished
            output is deleted. Jobs still waiting in the queue are not kept either.
          </p>
        </Dialog>
      )}
      {whenDone && (
        <WhenDoneDialog
          action={whenDone.action}
          at={whenDone.at}
          onCancel={() => {
            api.cancelWhenDone()
              .then(({ action, at }) => onWhenDone(action, at))
              .catch((e: ApiError) => notify.push("danger", "Could not cancel", e.message));
          }}
        />
      )}
      {confirm && (
        <Dialog
          title={confirm.title}
          icon={<TriangleAlert size={17} className="warn-text" />}
          onClose={() => setConfirm(null)}
          actions={
            <>
              <button
                className="btn"
                onClick={() => {
                  setConfirm(null);
                  if (confirm.remember && remember) changeSetting(confirm.remember.key, confirm.remember.no);
                  confirm.other?.run();
                }}
              >
                {confirm.other?.label ?? "Cancel"}
              </button>
              <button
                className={confirm.danger ? "btn danger" : "btn primary"}
                onClick={() => {
                  setConfirm(null);
                  if (confirm.remember && remember) changeSetting(confirm.remember.key, confirm.remember.yes);
                  confirm.run();
                }}
              >
                {confirm.action}
              </button>
            </>
          }
        >
          <p>{confirm.body}</p>
          {confirm.remember && (
            <span className="check-label">
              <Checkbox on={remember} onChange={setRemember} label="Remember my answer" />
              Remember my answer (Settings &gt; Prompts can change it)
            </span>
          )}
        </Dialog>
      )}
      {nameAsk && (
        <NameDialog
          title={nameAsk.title}
          initial={nameAsk.initial}
          description={nameAsk.description}
          note={nameAsk.note}
          onClose={() => setNameAsk(null)}
          onSubmit={(name, description) => void nameAsk.submit(name, description).then((ok) => ok && setNameAsk(null))}
        />
      )}
      {startCheck && (
        <StartDialog check={startCheck.check} ask={startCheck.ask} onStart={confirmStart} onClose={() => setStartCheck(null)} />
      )}
      {settingsOpen && (
        <SettingsPanel
          schema={boot.schema}
          values={values}
          themes={themes}
          native={boot.shell.native}
          category={settingsCategory}
          onCategory={setSettingsCategory}
          onNewTheme={newTheme}
          wiredShortcuts={WIRED_SHORTCUTS}
          onShortcuts={changeShortcuts}
          recipes={recipes}
          onChange={changeSetting}
          onReset={resetCategory}
          onPickFolder={pickFolder}
          onOpenThemes={openThemes}
          onClose={() => setSettingsOpen(false)}
        />
      )}
    </div>
    </ShortcutContext.Provider>
    </ProgressProvider>
  );
}
