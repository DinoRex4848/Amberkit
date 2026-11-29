import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CircleAlert, TriangleAlert, Unplug } from "lucide-react";
import { SettingsPanel } from "./components/SettingsPanel";
import { StartDialog, type ExistingAnswer } from "./components/StartDialog";
import { Dialog } from "./components/Dialog";
import type { SourceSelection } from "./components/SourcesPanel";
import { TopBar, type Section } from "./components/TopBar";
import type { CompareMode } from "./components/PreviewStage";
import { api, ApiError } from "./lib/api";
import { applyAppearance } from "./lib/appearance";
import { useNotify } from "./lib/notify";
import { ProgressProvider } from "./lib/progress";
import { findShortcut, isControl, isTyping } from "./lib/shortcuts";
import type { Bootstrap, Source, TrackLayout, LogLine, ModelsInfo, Project, QueueItem, Recipe, RuntimeStatus, StartCheck, Theme, Values } from "./lib/types";
import { LibraryView } from "./views/LibraryView";
import { WorkView } from "./views/WorkView";

type Names = Record<string, { name?: string; title?: string; drop?: string[] }>;

/** What Tracks & names sets for each file: typed output names and titles (empty boxes keep the source's),
 *  and the tracks unticked in its layout, which are left out. */
function namesOf(sources: Source[], layouts: TrackLayout[]): Names {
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

/** Shortcuts that already do something in milestone 0. */
const WIRED_SHORTCUTS = new Set(["section_work", "section_library", "settings", "open_folder", "start_queue", "toggle_sources", "zoom_in", "zoom_out", "zoom_reset", "rescan"]);

/** Keys a focused button, switch or slider uses itself; other plain keys still reach shortcuts. */
const CONTROL_KEYS = new Set([" ", "Enter", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown"]);

/** Shortcuts handled inside a view: passed on as an "amberkit:shortcut" event. */
const VIEW_SHORTCUTS = new Set(["zoom_in", "zoom_out", "zoom_reset"]);

/** When each unwired shortcut's feature arrives, for the "not wired" message. */
const SHORTCUT_MILESTONE: Record<string, string> = {
  save_recipe: "milestone 2",
  undo: "milestone 2",
  redo: "milestone 2",
  remove_selected: "milestone 2",
  toggle_layer: "milestone 2",
  layer_up: "milestone 2",
  layer_down: "milestone 2",
  frame_back: "milestone 3",
  frame_forward: "milestone 3",
  trim_start: "milestone 3",
  trim_end: "milestone 3",
  compare_mode: "milestone 3",
};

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
  const [log, setLog] = useState<LogLine[]>([]);
  const [models, setModels] = useState<ModelsInfo>({ models: [], problems: [], folder: "" });
  const [runtime, setRuntime] = useState<RuntimeStatus | null>(null);
  const [startCheck, setStartCheck] = useState<{ check: StartCheck; ids: string[]; recipe: Recipe; names: Names; ask: { lose: boolean; existing: boolean; engines: boolean }; existing: ExistingAnswer } | null>(null);
  const everConnected = useRef(false);
  const modelJobsDone = useRef(new Set<string>());
  const [closeAsk, setCloseAsk] = useState(false);

  // The window asks here before closing while a job runs (see shell/window.py).
  useEffect(() => {
    const w = window as unknown as { __amberkitAskClose?: () => void };
    w.__amberkitAskClose = () => setCloseAsk(true);
    return () => {
      delete w.__amberkitAskClose;
    };
  }, []);

  useEffect(() => {
    api
      .bootstrap()
      .then((b) => {
        setBoot(b);
        setValues(b.settings.values);
        setThemes(b.themes.themes);
        setProjectState(b.project);
        setQueue(b.queue);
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

  const modelsRef = useRef(models);
  modelsRef.current = models;

  // When a conversion or engine build finishes, the model list (with its engines) is read again.
  const onQueue = useCallback(
    (q: QueueItem[]) => {
      setQueue(q);
      const finished = q.filter((j) => (j.convert || j.engine) && j.state === "done" && !modelJobsDone.current.has(j.id));
      if (!finished.length) return;
      finished.forEach((j) => modelJobsDone.current.add(j.id));
      const fresh = finished.filter((j) => j.convert);
      for (const j of finished.filter((j) => j.engine)) notify.push("ok", "Engine ready", j.name.replace(/^Engine: /, ""));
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
          notify.push("ok", "Model converted", `${fresh.map((j) => j.name.replace(/^Convert: /, "")).join(", ")} is ready. Pick it in the Model layer.`);
        })
        .catch(() => undefined);
    },
    [notify],
  );

  const buildEngine = useCallback(
    (model: string, width: number, height: number) =>
      api
        .buildEngine(model, width, height)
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

  const tick = useCallback(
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
  const changeSetting = useCallback(
    (key: string, value: unknown) => {
      const previous = valuesRef.current[key];
      setValues((v) => ({ ...v, [key]: value })); // optimistic: appearance changes feel instant
      const seq = ++saveSeq.current;
      saveChain.current = saveChain.current
        .then(() => api.putSettings({ [key]: value }))
        .then((r) => {
          if (seq === saveSeq.current) setValues(r.values);
        })
        .catch((e: ApiError) => {
          // Undo just this change, unless something newer already replaced it.
          setValues((v) => (v[key] === value ? { ...v, [key]: previous } : v));
          notify.push("danger", "Could not save that setting", e.message);
        });
    },
    [notify],
  );

  const resetCategory = useCallback(
    (category: string) =>
      api
        .resetSettings(category)
        .then((r) => {
          setValues(r.values);
          notify.push("ok", "Settings reset to their defaults");
        })
        .catch((e: ApiError) => notify.push("danger", "Could not reset", e.message)),
    [notify],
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
    setProjectState(p);
    setLog(lines);
    const first = p.sources[0]?.id ?? "";
    setSelection({ ids: first ? [first] : [], focus: first, anchor: first });
  }, []);

  const openPath = useCallback(
    (path: string) =>
      api
        .openProject(path)
        .then((r) => showProject(r.project, r.log))
        .catch((e: ApiError) => notify.push("danger", "Could not open that folder", e.message)),
    [showProject, notify],
  );

  const openFolder = useCallback(async () => {
    const path = await pickFolder("Open a folder of videos", String(values["general.working_folder"] ?? ""));
    if (path) await openPath(path);
  }, [pickFolder, values, openPath]);

  const addFiles = useCallback(async () => {
    try {
      const { paths } = await api.pickFiles("Add videos", "videos", String(values["general.working_folder"] ?? ""));
      if (!paths.length) return;
      const r = await api.addFiles(paths);
      setProjectState(r.project);
      setLog(r.log);
    } catch (e) {
      notify.push("danger", "Could not add those files", (e as ApiError).message);
    }
  }, [values, notify]);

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
          "Change its colours in the file, then reopen Settings to see them.",
          { label: "Open themes folder", run: openThemes },
        );
      })
      .catch((e: ApiError) => notify.push("danger", "Could not create a theme", e.message));
  }, [values, changeSetting, notify, openThemes]);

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
    () => (shown ? shown.sources.filter((s) => s.ticked && !["done", "running", "queued"].includes(s.status) && s.size?.[0]) : []),
    [shown],
  );
  const jobs = startable.length;

  const runStart = useCallback(
    (ids: string[], recipe: Recipe, existing: ExistingAnswer, names: Names) =>
      api
        .start(ids, recipe, existing, names)
        .then((r) => {
          // The queue itself arrives over the event connection, which is always newest; a reply
          // can be older than an event that overtook it.
          if (r.skipped.length) notify.push("info", `${r.skipped.length} file${r.skipped.length === 1 ? "" : "s"} left out`, "The log says why.");
        })
        .catch((e: ApiError) => notify.push("danger", "Could not start", e.message)),
    [notify],
  );

  const start = useCallback(async () => {
    if (!shown) return;
    if (!startable.length) {
      notify.push("info", "Nothing to start", shown.sources.length ? "Tick the files to process. Files already done or in the queue are left as they are." : "Open a folder of videos first.");
      return;
    }
    const group = shown.groups[0];
    const ids = startable.filter((s) => s.group === group.id).map((s) => s.id);
    try {
      const names = namesOf(shown.sources.filter((s) => ids.includes(s.id)), shown.layouts);
      const check = await api.checkStart(ids, group.recipe, names);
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
        lose: values["prompts.would_lose"] !== "continue",
        existing: !existing,
        engines: values["prompts.engine_build"] !== "build",
      };
      const needed =
        check.errors.length > 0 ||
        (ask.lose && check.warnings.length > 0) ||
        (ask.existing && check.existing.length > 0) ||
        (ask.engines && check.engines.length > 0);
      if (needed) setStartCheck({ check, ids, recipe: group.recipe, names, ask, existing: existing || "skip" });
      else await runStart(ids, group.recipe, existing || "overwrite", names);
    } catch (e) {
      notify.push("danger", "Could not start", (e as ApiError).message);
    }
  }, [shown, startable, values, notify, runStart]);

  const confirmStart = useCallback(
    (answer: ExistingAnswer, remember: boolean) => {
      if (!startCheck) return;
      const { check, ask, ids, recipe, names } = startCheck;
      const existing = ask.existing ? answer : startCheck.existing;
      setStartCheck(null);
      if (remember) {
        if (ask.lose && check.warnings.length) changeSetting("prompts.would_lose", "continue");
        if (ask.existing && check.existing.length) changeSetting("prompts.output_exists", answer);
        if (ask.engines && check.engines.length) changeSetting("prompts.engine_build", "build");
      }
      void runStart(ids, recipe, existing, names);
    },
    [startCheck, runStart, changeSetting],
  );

  // F5: read the open folder again, picking up new, renamed and removed files. The recipe, ticks and
  // typed names of files still there are kept.
  const rescan = useCallback(async () => {
    const old = project;
    if (!old?.path) {
      notify.push("info", "No folder to rescan", "Rescan reads an opened folder again. Loose files are not rescanned.");
      return;
    }
    try {
      const r = await api.openProject(old.path);
      const before = new Map(old.sources.map((s) => [s.path ?? s.name, s]));
      const sources = r.project.sources.map((s) => {
        const was = before.get(s.path ?? s.name);
        return was ? { ...s, ticked: s.ticked && was.ticked, outName: was.outName, outTitle: was.outTitle } : s;
      });
      const groups = r.project.groups.map((g, i) => ({ ...g, recipe: old.groups[i]?.recipe ?? g.recipe }));
      // Unticked tracks carry over to the layout the same files are in now.
      const layouts = r.project.layouts.map((l) => {
        const file = sources.find((s) => s.layout === l.id);
        const was = file && before.get(file.path ?? file.name);
        const oldLayout = was && old.layouts.find((x) => x.id === was.layout);
        if (!oldLayout) return l;
        return { ...l, tracks: l.tracks.map((t) => ({ ...t, keep: oldLayout.tracks.find((x) => x.id === t.id)?.keep ?? t.keep })) };
      });
      setProjectState({ ...r.project, sources, groups, layouts });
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
  }, [project, selection, notify]);

  const jobAction = useCallback(
    (action: "cancel" | "remove" | "clear" | "show", job?: QueueItem) => {
      const done = () => undefined; // the change arrives over the event connection
      const fail = (e: ApiError) => notify.push("danger", "Could not do that", e.message);
      if (action === "cancel" && job) api.cancelJob(job.id).then(done).catch(fail);
      else if (action === "remove" && job) api.removeJob(job.id).then(done).catch(fail);
      else if (action === "clear") api.clearFinished().then(done).catch(fail);
      else if (action === "show" && job?.output)
        api
          .showFile(job.output)
          .then((r) => !r.opened && notify.push("info", "The output is in", r.path))
          .catch(fail);
    },
    [notify],
  );

  // Keyboard shortcuts, read from shortcuts.toml.
  const shortcuts = boot?.schema.shortcuts;
  useEffect(() => {
    if (!shortcuts) return;
    const onKey = (e: KeyboardEvent) => {
      // A card, menu or field that already used the key keeps it.
      if (e.defaultPrevented) return;
      const sc = findShortcut(e, shortcuts);
      if (!sc) return;
      const modified = e.ctrlKey || e.metaKey || e.altKey || /^F\d+$/.test(e.key);
      // Plain keys belong to whatever control has focus: Space presses a focused
      // button or switch, arrows move a slider, and so on.
      if (!modified && (isTyping(e.target) || (isControl(e.target) && CONTROL_KEYS.has(e.key)))) return;
      if (settingsOpen && sc.id !== "settings") return;
      e.preventDefault();
      if (sc.id === "settings") setSettingsOpen((o) => !o);
      else if (sc.id === "section_work") setSection("work");
      else if (sc.id === "section_library") setSection("library");
      else if (sc.id === "open_folder") void openFolder();
      else if (sc.id === "start_queue") void start();
      else if (sc.id === "rescan") void rescan();
      else if (VIEW_SHORTCUTS.has(sc.id)) window.dispatchEvent(new CustomEvent("amberkit:shortcut", { detail: sc.id }));
      else if (sc.id === "toggle_sources" && section === "work" && project) {
        const chosen = project.sources.filter((s) => selection.ids.includes(s.id));
        tick(selection.ids, !chosen.every((s) => s.ticked));
      }
      else notify.notWired(`${sc.label} (${sc.keys})`, SHORTCUT_MILESTONE[sc.id]);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [shortcuts, settingsOpen, openFolder, start, rescan, notify, section, project, selection, tick]);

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
    <ProgressProvider enabled onConnection={onConnection} onQueue={onQueue} onLog={onLog}>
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
            selection={selection}
            onSelection={setSelection}
            onTick={tick}
            encoders={boot.encoders}
            showEncodeRules={values["advanced.encode_rules"] !== false}
            onEncodeRulesSeen={() => changeSetting("advanced.encode_rules", false)}
          />
        )}
        {section === "library" && (
          <LibraryView
            recipes={shown.recipes}
            models={models}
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
                  api.quit().catch((e: ApiError) => notify.push("danger", "Could not close", e.message));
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
          onChange={changeSetting}
          onReset={resetCategory}
          onPickFolder={pickFolder}
          onOpenThemes={openThemes}
          onClose={() => setSettingsOpen(false)}
        />
      )}
    </div>
    </ProgressProvider>
  );
}
