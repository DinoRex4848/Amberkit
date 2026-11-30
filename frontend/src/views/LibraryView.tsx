import { useEffect, useState, type ReactNode } from "react";
import { Box, Clapperboard, Copy, Download, FileCode, FolderOpen, Gauge, Globe, LayoutGrid, List, Pencil, Plus, RefreshCw, ScrollText, Trash2, Upload } from "lucide-react";
import { CatalogDialog } from "../components/CatalogDialog";
import { ModelDialog } from "../components/ModelDialog";
import { Dialog } from "../components/Dialog";
import { api, type ApiError } from "../lib/api";
import { Eyebrow, Segmented, Tag } from "../components/controls";
import { isMenuKey, useMenu, type MenuItem } from "../lib/menu";
import { useNotify } from "../lib/notify";
import { activeBuild, clock, engineText, sizeText } from "../lib/engines";
import { useProgress } from "../lib/progress";
import type { FilterEntry, ModelsInfo, Profile, QueueItem, RecipeEntry } from "../lib/types";

type Tab = "recipes" | "filters" | "profiles" | "models";
type View = "grid" | "list";

interface Entry {
  id?: string;
  name: string;
  tag: string;
  description: string;
  builtin: boolean;
}

const KIND: Record<Tab, { one: string; icon: ReactNode; milestone: string; banner: string }> = {
  recipes: {
    one: "recipe",
    icon: <ScrollText size={22} />,
    milestone: "milestone 2",
    banner: "Built-in recipes and your own. Double-click one to use it for the selected file's group. Save a recipe from the save button beside the recipe list.",
  },
  filters: {
    one: "VS filter",
    icon: <FileCode size={22} />,
    milestone: "milestone 2",
    banner:
      "VapourSynth filters. Double-click one to add it to the recipe as a layer; double-click the layer to edit its script. Built-in filters are read-only: duplicate one to make your own.",
  },
  profiles: {
    one: "encoder profile",
    icon: <Clapperboard size={22} />,
    milestone: "milestone 2",
    banner: "Saved encode settings. Double-click one to load it into the recipe's Encode part. Save one from the Encode editor.",
  },
  models: {
    one: "model",
    icon: <Box size={22} />,
    milestone: "milestone 5",
    banner:
      "AI models for upscaling. Download one from the Catalog, or add an .onnx model or .pth / .safetensors weights, which are converted to ONNX. Right-click a model to build its engine ahead of time.",
  },
};

// Remembered while Amberkit is open, like a file manager's view setting.
let lastTab: Tab = "recipes";
let lastView: View = "grid";

/** Library section: recipes, VS filters and encoder profiles. */
export function LibraryView({
  recipes,
  profiles,
  onUseRecipe,
  onDeleteRecipe,
  onDuplicateRecipe,
  onUseProfile,
  onDeleteProfile,
  filters,
  onAddFilter,
  onDuplicateFilter,
  onDeleteFilter,
  onImport,
  onOpenFolder,
  onRename,
  models,
  onAddModel,
  onModels,
  onOpenModels,
  onOpenEngines,
  onBuildEngine,
  queue,
  sizes,
}: {
  recipes: RecipeEntry[];
  profiles: Profile[];
  onUseRecipe: (id: string) => void;
  onDeleteRecipe: (entry: RecipeEntry) => void;
  onDuplicateRecipe: (entry: RecipeEntry) => void;
  onUseProfile: (id: string) => void;
  onDeleteProfile: (entry: Profile) => void;
  filters: FilterEntry[];
  onAddFilter: (entry: FilterEntry) => void;
  onDuplicateFilter: (entry: FilterEntry) => void;
  onDeleteFilter: (entry: FilterEntry) => void;
  onImport: (kind: "recipe" | "profile" | "filter") => void;
  onOpenFolder: (target: "recipes" | "profiles" | "filters") => void;
  onRename: (kind: "recipe" | "filter" | "profile" | "model", item: { id: string; name: string; description?: string }) => void;
  models: ModelsInfo;
  onAddModel: () => void;
  /** The model list changed here (a model or engines deleted). */
  onModels: (m: ModelsInfo) => void;
  onOpenModels: () => void;
  onOpenEngines: () => void;
  onBuildEngine: (model: string, width: number, height: number, dynamic?: boolean) => void;
  queue: QueueItem[];
  /** Picture sizes of the open project's files, as "1920×1080". */
  sizes: string[];
}) {
  const notify = useNotify();
  const { notWired } = notify;
  const { openMenu } = useMenu();
  const [tab, setTabState] = useState<Tab>(lastTab);
  const [view, setViewState] = useState<View>(lastView);
  const setTab = (t: Tab) => setTabState((lastTab = t));
  const setView = (v: View) => setViewState((lastView = v));
  const [catalogOpen, setCatalogOpen] = useState(false);
  // The model whose details are open (Open… or a double-click).
  const [details, setDetails] = useState<string | null>(null);
  // A model, or every engine, about to be deleted: asked first.
  const [confirm, setConfirm] = useState<{ title: string; body: string; action: string; run: () => Promise<void> } | null>(null);
  const [cache, setCache] = useState<{ bytes: number; engines: number } | null>(null);
  const readCache = () => api.engineCache().then(setCache).catch(() => undefined);
  useEffect(() => {
    if (tab === "models") void readCache();
    // Built engines come and go with the queue.
  }, [tab, models]);
  const fail = (e: unknown) => notify.push("danger", "Could not do that", (e as ApiError).message);
  const benchmark = (id: string, name: string, size: string) => {
    const [w, h] = size.split("×").map(Number);
    api
      .benchmarkModel(id, w, h)
      .then(() => notify.push("info", `Benchmarking ${name} at ${size}`, "It is in the queue (after its engine is built, if it is not yet)."))
      .catch(fail);
  };
  const deleteEngines = (id: string, name: string) =>
    api
      .deleteEngines(id)
      .then((r) => {
        onModels(r);
        notify.push("ok", `Removed ${r.removed} engine${r.removed === 1 ? "" : "s"} of ${name}`, "They are built again when a job needs them.");
      })
      .catch(fail);
  // A dynamic engine covers 1920×1088, or the largest open file when that is larger.
  const buildDynamic = (id: string) => {
    const [w, h] = sizes.reduce(
      (best, size) => {
        const [sw, sh] = size.split("×").map(Number);
        return [Math.max(best[0], sw || 0), Math.max(best[1], sh || 0)];
      },
      [1920, 1080],
    );
    onBuildEngine(id, w, h, true);
  };

  const entries: Record<Tab, Entry[]> = {
    recipes: recipes.map((r) => ({ id: r.id, name: r.name, tag: r.builtin ? "BUILT IN" : "YOURS", description: r.description, builtin: r.builtin })),
    filters: filters.map((f) => ({ id: f.id, name: f.name, tag: (f.category || "Other").toUpperCase(), description: f.description, builtin: f.builtin })),
    profiles: profiles.map((p) => ({ id: p.id, name: p.name, tag: p.builtin ? "BUILT IN" : "YOURS", description: p.description, builtin: p.builtin })),
    models: models.models.map((m) => {
      const busy = activeBuild(queue, m.id);
      // The user's own description; until there is one, what Amberkit knows about it. Engines are built
      // for each size when needed, so they are not listed here.
      const about = m.description || `${m.scale}× upscaler${m.arch ? ` · ${m.arch}` : ""} · ${m.precision.toUpperCase()}. Right-click > Rename to describe it.`;
      const built = (m.engines ?? []).filter((x) => x.usable !== false);
      const enginesText = built.length
        ? ` Engines: ${built
            .map((x) => {
              const speeds = x.dynamic
                ? Object.entries(x.benchmarks ?? {}).map(([size, fps]) => `${size.replace("x", "×")}: ${fps.toFixed(1)} fps`)
                : x.fps
                  ? [`${x.fps.toFixed(1)} fps`]
                  : [];
              return `${engineText(x)}${speeds.length ? ` (${speeds.join(", ")})` : ""}`;
            })
            .join(", ")}.`
        : "";
      const credit = m.author || m.licence ? ` ${[m.author && `By ${m.author}`, m.licence].filter(Boolean).join(" · ")}.` : "";
      return {
        id: m.id,
        name: m.name,
        tag: `${m.scale}×`,
        description: busy
          ? `Building ${busy.dynamic ? "a dynamic engine" : `an engine for ${sizeText(busy.size![0], busy.size![1])}`}… ${m.description ?? ""}`
          : about + credit + enginesText,
        builtin: false,
      };
    }),
  };
  const kind = KIND[tab];
  const items = entries[tab];

  const open = (e: Entry) =>
    tab === "recipes" && e.id
      ? onUseRecipe(e.id)
      : tab === "profiles" && e.id
        ? onUseProfile(e.id)
        : tab === "filters" && filterOf(e)
          ? onAddFilter(filterOf(e)!)
          : tab === "models" && e.id
            ? setDetails(e.id)
            : notWired(`Open the ${e.name} ${kind.one}`, kind.milestone);
  const filterOf = (e: Entry) => filters.find((f) => f.id === e.id);
  const renameEntry = (e: Entry) => {
    if (!e.id || e.builtin) return;
    const kind = ({ recipes: "recipe", filters: "filter", profiles: "profile", models: "model" } as const)[tab];
    const own = tab === "models" ? models.models.find((m) => m.id === e.id)?.description : e.description;
    onRename(kind, { id: e.id, name: e.name, description: own ?? "" });
  };
  const recipeOf = (e: Entry) => recipes.find((r) => r.id === e.id);
  const profileOf = (e: Entry) => profiles.find((p) => p.id === e.id);
  const menu = (e: Entry): MenuItem[] => [
    { heading: e.name },
    ...(tab === "models"
      ? [
          { label: "Open models folder", icon: <FolderOpen size={14} />, onSelect: onOpenModels },
          ...[...new Set([...sizes, "1920×1080"])].map((size) => ({
            label: `Build engine for ${size}`,
            icon: <RefreshCw size={14} />,
            onSelect: () => {
              const [w, h] = size.split("×").map(Number);
              if (e.id) onBuildEngine(e.id, w, h);
            },
          })),
          {
            label: "Build a dynamic engine (any size up to 1920×1088)",
            icon: <RefreshCw size={14} />,
            disabled: !!models.models.find((m) => m.id === e.id)?.engines?.some((x) => x.dynamic && x.usable !== false),
            onSelect: () => e.id && buildDynamic(e.id),
          },
          ...[...new Set([...sizes, "1920×1080"])].map((size) => ({
            label: `Benchmark at ${size}`,
            icon: <Gauge size={14} />,
            onSelect: () => e.id && benchmark(e.id, e.name, size),
          })),
          {
            label: "Delete its engines",
            icon: <Trash2 size={14} />,
            disabled: !models.models.find((m) => m.id === e.id)?.engines?.length,
            onSelect: () => e.id && void deleteEngines(e.id, e.name),
          },
          { separator: true } as MenuItem,
        ]
      : []),
    {
      label: e.builtin ? "Rename (built-ins are read-only)" : "Rename…",
      icon: <Pencil size={14} />,
      keys: "F2",
      disabled: e.builtin,
      onSelect: () => renameEntry(e),
    },
    {
      label: tab === "filters" ? "Add to the recipe" : tab === "recipes" ? "Use for this group" : tab === "profiles" ? "Load into Encode" : "Open…",
      icon: <Pencil size={14} />,
      keys: "Double-click",
      onSelect: () => open(e),
    },
    ...(tab === "recipes"
      ? [{ label: "Duplicate", icon: <Copy size={14} />, onSelect: () => recipeOf(e) && onDuplicateRecipe(recipeOf(e)!) }]
      : tab === "filters"
        ? [{ label: "Duplicate as your own", icon: <Copy size={14} />, onSelect: () => filterOf(e) && onDuplicateFilter(filterOf(e)!) }]
        : []),
    ...(tab !== "models"
      ? [{ label: `Open ${tab === "recipes" ? "recipes" : tab === "filters" ? "filters" : "profiles"} folder (to share a file)`, icon: <Upload size={14} />, onSelect: () => onOpenFolder(tab) }]
      : []),
    { separator: true },
    {
      label: e.builtin ? "Delete (built-ins are read-only)" : "Delete",
      icon: <Trash2 size={14} />,
      danger: true,
      disabled: e.builtin,
      onSelect: () =>
        tab === "recipes" && recipeOf(e)
          ? onDeleteRecipe(recipeOf(e)!)
          : tab === "profiles" && profileOf(e)
            ? onDeleteProfile(profileOf(e)!)
            : tab === "filters" && filterOf(e)
              ? onDeleteFilter(filterOf(e)!)
              : tab === "models" && e.id
                ? setConfirm({
                    title: `Delete ${e.name}?`,
                    body: "The model is deleted from your models folder, with the engines built for it. Recipes that use it will need another model. This cannot be undone.",
                    action: "Delete the model",
                    run: () =>
                      api.deleteModel(e.id!).then((r) => {
                        onModels(r);
                        notify.push("ok", `Deleted ${r.deleted}`);
                      }),
                  })
                : notWired(`Delete a ${kind.one}`, kind.milestone),
    },
  ];

  return (
    <div className="section-view library">
      <section className="section-main">
        <div className="tabs strip">
          {(
            [
              ["recipes", "Recipes"],
              ["filters", "VS Filters"],
              ["profiles", "Encoder profiles"],
              ["models", "Models"],
            ] as const
          ).map(([id, label]) => (
            <button key={id} className={tab === id ? "tab on" : "tab"} onClick={() => setTab(id)}>
              {label}
              <em className="count">{entries[id].length}</em>
            </button>
          ))}
        </div>
        <div className="editor-body">
          <div className="lib-head">
            <div className="msg msg-info">{kind.banner}</div>
            <span className="grow" />
            {tab === "models" && (
              <>
                <button className="btn small" onClick={onOpenModels} title="Your models: one .onnx, or a folder per converted model">
                  <FolderOpen size={13} /> Models folder
                </button>
                <button className="btn small" onClick={onOpenEngines} title="Engines built on this computer. Safe to delete; they are built again when needed">
                  <FolderOpen size={13} /> Engines folder
                </button>
                <button
                  className="btn small"
                  disabled={!cache?.engines}
                  title="Delete every built engine. They are built again, for each size, when a job needs them"
                  onClick={() =>
                    setConfirm({
                      title: "Clear all engines?",
                      body: `${cache?.engines ?? 0} engines (${((cache?.bytes ?? 0) / 1e9).toFixed(1)} GB) are deleted. Each is built again, which takes a few minutes, the next time a job needs it.`,
                      action: "Clear the engines",
                      run: () =>
                        api.clearEngines().then((r) => {
                          onModels(r);
                          setCache({ bytes: r.bytes, engines: 0 });
                          notify.push("ok", `Cleared ${r.removed} engine${r.removed === 1 ? "" : "s"}`);
                        }),
                    })
                  }
                >
                  <Trash2 size={13} /> Engines {cache ? `${(cache.bytes / 1e9).toFixed(1)} GB` : ""}
                </button>
                <button className="btn small" onClick={() => setCatalogOpen(true)} title="Download models from the catalog, with their licences">
                  <Globe size={13} /> Catalog
                </button>
              </>
            )}
            <button
              className="btn small"
              title={tab === "models" ? "Add an .onnx model, or .pth / .safetensors weights to convert" : undefined}
              onClick={() =>
                tab === "models" ? void onAddModel() : tab === "recipes" ? onImport("recipe") : tab === "profiles" ? onImport("profile") : onImport("filter")
              }
            >
              <Download size={13} /> Import
            </button>
            <Segmented<View>
              value={view}
              onChange={setView}
              options={[
                { value: "grid", label: "", icon: <LayoutGrid size={14} />, title: "Show as tiles" },
                { value: "list", label: "", icon: <List size={14} />, title: "Show as a list" },
              ]}
            />
          </div>

          {tab === "models" && <ModelActivity queue={queue} />}
          <div className={view === "grid" ? "lib-grid" : "lib-rows"}>
            <button
              className="lib-item lib-new"
              onClick={() =>
                tab === "models"
                  ? onAddModel()
                  : notify.push(
                      "info",
                      tab === "recipes" ? "Making a recipe" : tab === "filters" ? "Making a VS filter" : "Making an encoder profile",
                      tab === "recipes"
                        ? "Set up the recipe in Work, then press the save button beside the recipe list (Ctrl+S)."
                        : tab === "filters"
                          ? "In Work, choose Add layer > Custom script, write the script, then press Save as a new filter."
                          : "Set up the Encode part in Work, then press Save as profile in the Encode editor.",
                    )
              }
            >
              <span className="lib-icon">
                <Plus size={22} />
              </span>
              <span className="lib-name">{tab === "models" ? "Add a model" : `New ${kind.one}`}</span>
            </button>
            {items.map((e) => (
              <div
                key={e.id ?? e.name}
                className="lib-item"
                tabIndex={0}
                title={view === "grid" ? e.description : undefined}
                onDoubleClick={() => open(e)}
                onContextMenu={(ev) => openMenu(ev, menu(e))}
                onKeyDown={(ev) => {
                  if (ev.key === "Enter") open(e);
                  if (ev.key === "F2") renameEntry(e);
                  if (isMenuKey(ev)) openMenu(ev, menu(e));
                }}
              >
                <span className="lib-icon">{kind.icon}</span>
                <span className="lib-name" title={e.name}>{e.name}</span>
                <span className="lib-desc">{e.description}</span>
                <Tag>{e.tag}</Tag>
              </div>
            ))}
          </div>
          <Eyebrow small>DOUBLE-CLICK TO OPEN · RIGHT-CLICK FOR MORE</Eyebrow>
        </div>
      </section>
      {confirm && (
        <Dialog
          title={confirm.title}
          icon={<Trash2 size={17} className="danger-text" />}
          onClose={() => setConfirm(null)}
          actions={
            <>
              <span className="grow" />
              <button className="btn" onClick={() => setConfirm(null)}>
                Cancel
              </button>
              <button
                className="btn danger"
                onClick={() => {
                  const run = confirm.run;
                  setConfirm(null);
                  run().catch(fail);
                }}
              >
                {confirm.action}
              </button>
            </>
          }
        >
          <p>{confirm.body}</p>
        </Dialog>
      )}
      {details &&
        (() => {
          const m = models.models.find((x) => x.id === details);
          if (!m) return null;
          const busy = activeBuild(queue, m.id);
          const entry = entries.models.find((x) => x.id === m.id)!;
          return (
            <ModelDialog
              model={m}
              building={busy ? (busy.dynamic ? "dynamic" : sizeText(busy.size![0], busy.size![1])) : ""}
              onClose={() => setDetails(null)}
              onRename={() => {
                setDetails(null);
                renameEntry(entry);
              }}
              onShowFile={() => void api.showFile(m.path ?? "").catch(fail)}
              onBuildDynamic={() => buildDynamic(m.id)}
              onBenchmark={() => benchmark(m.id, m.name, sizes[0] ?? "1920×1080")}
              onDeleteEngines={() => void deleteEngines(m.id, m.name)}
            />
          );
        })()}
      {catalogOpen && (
        <CatalogDialog
          onClose={() => setCatalogOpen(false)}
          onQueued={(name) => notify.push("ok", `Downloading ${name}`, "It is in the queue, and appears with your models when it is ready.")}
        />
      )}
    </div>
  );
}

/** Conversions and engine builds that are waiting or running, with what they are doing right now. */
function ModelActivity({ queue }: { queue: QueueItem[] }) {
  const live = useProgress();
  const [now, setNow] = useState(() => Date.now() / 1000);
  const active = queue.filter((q) => (q.convert || q.engine) && (q.state === "queued" || q.state === "running"));
  useEffect(() => {
    if (!active.length) return;
    const t = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(t);
  }, [active.length]);
  if (!active.length) return null;
  return (
    <div className="model-activity">
      {active.map((q) => {
        const p = live.jobs[q.id];
        const running = q.state === "running";
        return (
          <div key={q.id} className="activity-row">
            <span className="activity-name">{q.name}</span>
            <span className="muted grow">{running ? (p?.detail ?? q.detail) : "Waiting in the queue"}</span>
            {running && q.started ? <span className="num muted">{clock(now - q.started)}</span> : null}
            <div className="meter">
              <i style={{ width: `${running ? (p?.progress ?? q.progress) : 0}%` }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}
