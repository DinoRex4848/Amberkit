import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CircleAlert, Unplug } from "lucide-react";
import { SettingsPanel } from "./components/SettingsPanel";
import type { SourceSelection } from "./components/SourcesPanel";
import { TopBar, type Section } from "./components/TopBar";
import type { CompareMode } from "./components/PreviewStage";
import { api, ApiError } from "./lib/api";
import { applyAppearance } from "./lib/appearance";
import { useNotify } from "./lib/notify";
import { ProgressProvider } from "./lib/progress";
import { findShortcut, isControl, isTyping } from "./lib/shortcuts";
import type { Bootstrap, Project, Theme, Values } from "./lib/types";
import { LibraryView } from "./views/LibraryView";
import { WorkView } from "./views/WorkView";

/** Shortcuts that already do something in milestone 0. */
const WIRED_SHORTCUTS = new Set(["section_work", "section_library", "settings", "open_folder", "start_queue", "toggle_sources", "zoom_in", "zoom_out", "zoom_reset"]);

/** Keys a focused button, switch or slider uses itself; other plain keys still reach shortcuts. */
const CONTROL_KEYS = new Set([" ", "Enter", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown"]);

/** Shortcuts handled inside a view: passed on as an "amberkit:shortcut" event. */
const VIEW_SHORTCUTS = new Set(["zoom_in", "zoom_out", "zoom_reset"]);

/** When each unwired shortcut's feature arrives, for the "not wired" message. */
const SHORTCUT_MILESTONE: Record<string, string> = {
  rescan: "milestone 1",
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
  const everConnected = useRef(false);

  useEffect(() => {
    api
      .bootstrap()
      .then((b) => {
        setBoot(b);
        setValues(b.settings.values);
        setThemes(b.themes.themes);
        setProjectState(b.project);
        const first = b.project.preview.source;
        setSelection({ ids: [first], focus: first, anchor: first });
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

  const openFolder = useCallback(async () => {
    const path = await pickFolder("Open a folder of videos", String(values["general.working_folder"] ?? ""));
    if (path) notify.notWired(`Reading ${path}`, "milestone 1. The example project stays for now");
  }, [pickFolder, values, notify]);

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

  const jobs = project ? project.sources.filter((s) => s.ticked && s.status !== "done").length : 0;
  const start = useCallback(() => notify.notWired("Start queue", "milestone 1"), [notify]);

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
      else if (sc.id === "start_queue") start();
      else if (VIEW_SHORTCUTS.has(sc.id)) window.dispatchEvent(new CustomEvent("amberkit:shortcut", { detail: sc.id }));
      else if (sc.id === "toggle_sources" && section === "work" && project) {
        const chosen = project.sources.filter((s) => selection.ids.includes(s.id));
        tick(selection.ids, !chosen.every((s) => s.ticked));
      }
      else notify.notWired(`${sc.label} (${sc.keys})`, SHORTCUT_MILESTONE[sc.id]);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [shortcuts, settingsOpen, openFolder, start, notify, section, project, selection, tick]);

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
  if (!boot || !project) return null;

  return (
    <ProgressProvider enabled onConnection={onConnection}>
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
            project={project}
            setProject={setProject}
            defaultCompare={defaultCompare}
            onAddSources={openFolder}
            selection={selection}
            onSelection={setSelection}
            onTick={tick}
            encoders={boot.encoders}
            showEncodeRules={values["advanced.encode_rules"] !== false}
            onEncodeRulesSeen={() => changeSetting("advanced.encode_rules", false)}
          />
        )}
        {section === "library" && (
          <LibraryView recipes={project.recipes} />
        )}
      </main>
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
