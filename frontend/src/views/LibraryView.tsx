import { useEffect, useState, type ReactNode } from "react";
import { Box, Clapperboard, Copy, Download, FileCode, FolderOpen, Gauge, Globe, LayoutGrid, List, Pencil, Plus, RefreshCw, ScrollText, Trash2, Upload } from "lucide-react";
import { Eyebrow, Segmented, Tag } from "../components/controls";
import { isMenuKey, useMenu, type MenuItem } from "../lib/menu";
import { useNotify } from "../lib/notify";
import { activeBuild, clock, sizeText } from "../lib/engines";
import { useProgress } from "../lib/progress";
import type { ModelsInfo, QueueItem } from "../lib/types";

type Tab = "recipes" | "filters" | "profiles" | "models";
type View = "grid" | "list";

interface Entry {
  id?: string;
  name: string;
  tag: string;
  description: string;
  builtin: boolean;
}

const RECIPE_TEXT: Record<string, string> = {
  "Upscale 2× (pick a model)": "One model layer and an encode. Choose the model when you use it.",
  "Upscale and finish a season": "Upscale, encode, then keep the chosen tracks and name every episode.",
  "Clean up: light denoise": "A gentle denoise pass and a high-quality encode.",
  "Shrink: AV1": "Re-encode to AV1 to save space. Tracks are carried across unchanged.",
  "Shrink: HEVC": "Re-encode to HEVC to save space. Tracks are carried across unchanged.",
  "Remux: keep chosen languages": "No re-encode. Keeps only the audio and subtitle languages you pick.",
  "Fix names and metadata": "Edits titles and track names in place. Takes seconds.",
};

const FILTERS: Entry[] = [
  { name: "Resize", tag: "SCALE", description: "Change the frame size with a choice of kernel.", builtin: true },
  { name: "Crop", tag: "SCALE", description: "Trim black borders or unwanted edges.", builtin: true },
  { name: "Denoise (Light)", tag: "DENOISE", description: "Spatial denoise for clean sources.", builtin: true },
  { name: "Denoise (Strong)", tag: "DENOISE", description: "Heavier temporal denoise for grainy sources.", builtin: true },
  { name: "Deband", tag: "CLEAN UP", description: "Smooths colour banding in gradients.", builtin: true },
  { name: "Sharpen", tag: "DETAIL", description: "Adds edge contrast.", builtin: true },
  { name: "Grain", tag: "DETAIL", description: "Adds fine film grain, for example after a denoise.", builtin: true },
  { name: "Deinterlace", tag: "FIX", description: "Turns interlaced video into whole frames.", builtin: true },
];

const PROFILES: Entry[] = [
  { name: "AV1 · 10-bit", tag: "SVT-AV1", description: "Small files, slow to encode. Keeps HDR10.", builtin: true },
  { name: "HEVC · 10-bit", tag: "X265", description: "Widely playable, keeps HDR10.", builtin: true },
  { name: "H.264 · 8-bit", tag: "X264", description: "Plays everywhere. No HDR.", builtin: true },
  { name: "FFV1 · lossless", tag: "FFV1", description: "Lossless, very large. For intermediates and archives.", builtin: true },
];

const KIND: Record<Tab, { one: string; icon: ReactNode; milestone: string; banner: string }> = {
  recipes: {
    one: "recipe",
    icon: <ScrollText size={22} />,
    milestone: "milestone 2",
    banner: "Starter recipes, as they will ship. Saving, loading and editing recipes arrives in milestone 2.",
  },
  filters: {
    one: "VS filter",
    icon: <FileCode size={22} />,
    milestone: "milestone 2",
    banner:
      "VapourSynth filters. Double-click one to open it in the script editor, where you can change its code and its sliders. The editor arrives in milestone 2.",
  },
  profiles: {
    one: "encoder profile",
    icon: <Clapperboard size={22} />,
    milestone: "milestone 2",
    banner: "Encoder profiles arrive in milestone 2.",
  },
  models: {
    one: "model",
    icon: <Box size={22} />,
    milestone: "milestone 5",
    banner:
      "AI models for upscaling. Add an .onnx model, or .pth / .safetensors weights, which are converted to ONNX. Right-click a model to build its engine ahead of time. The catalog arrives in milestone 5.",
  },
};

// Remembered while Amberkit is open, like a file manager's view setting.
let lastTab: Tab = "recipes";
let lastView: View = "grid";

/** Library section: recipes, VS filters and encoder profiles. */
export function LibraryView({
  recipes,
  models,
  onAddModel,
  onOpenModels,
  onOpenEngines,
  onBuildEngine,
  queue,
  sizes,
}: {
  recipes: string[];
  models: ModelsInfo;
  onAddModel: () => void;
  onOpenModels: () => void;
  onOpenEngines: () => void;
  onBuildEngine: (model: string, width: number, height: number) => void;
  queue: QueueItem[];
  /** Picture sizes of the open project's files, as "1920×1080". */
  sizes: string[];
}) {
  const { notWired } = useNotify();
  const { openMenu } = useMenu();
  const [tab, setTabState] = useState<Tab>(lastTab);
  const [view, setViewState] = useState<View>(lastView);
  const setTab = (t: Tab) => setTabState((lastTab = t));
  const setView = (v: View) => setViewState((lastView = v));

  const entries: Record<Tab, Entry[]> = {
    recipes: recipes.map((r) => ({ name: r, tag: "STARTER", description: RECIPE_TEXT[r] ?? "", builtin: true })),
    filters: FILTERS,
    profiles: PROFILES,
    models: models.models.map((m) => {
      const built = m.engines?.length ? `Engines: ${m.engines.map((e) => sizeText(e.width, e.height)).join(", ")}` : "No engine yet";
      const busy = activeBuild(queue, m.id);
      return {
        id: m.id,
        name: m.name,
        tag: `${m.scale}×`,
        description: `${busy ? `Building an engine for ${sizeText(busy.size![0], busy.size![1])}…` : built} · ${m.precision.toUpperCase()} model`,
        builtin: false,
      };
    }),
  };
  const kind = KIND[tab];
  const items = entries[tab];

  const open = (e: Entry) => notWired(`Open the ${e.name} ${kind.one}`, kind.milestone);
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
          { label: "Benchmark", icon: <Gauge size={14} />, onSelect: () => notWired("Benchmark a model", "milestone 5") },
          { separator: true } as MenuItem,
        ]
      : []),
    { label: tab === "filters" ? "Edit script…" : "Open…", icon: <Pencil size={14} />, keys: "Double-click", onSelect: () => open(e) },
    { label: "Duplicate", icon: <Copy size={14} />, onSelect: () => notWired(`Duplicate a ${kind.one}`, kind.milestone) },
    { label: "Export…", icon: <Upload size={14} />, onSelect: () => notWired(`Export a ${kind.one}`, kind.milestone) },
    { separator: true },
    {
      label: e.builtin ? "Delete (built-ins are read-only)" : "Delete",
      icon: <Trash2 size={14} />,
      danger: true,
      disabled: e.builtin,
      onSelect: () => notWired(`Delete a ${kind.one}`, kind.milestone),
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
                <button className="btn small" onClick={() => notWired("Model catalog", "milestone 5")}>
                  <Globe size={13} /> Catalog
                </button>
              </>
            )}
            <button
              className="btn small"
              title={tab === "models" ? "Add an .onnx model, or .pth / .safetensors weights to convert" : undefined}
              onClick={() => (tab === "models" ? void onAddModel() : notWired(`Import a ${kind.one}`, kind.milestone))}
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
            <button className="lib-item lib-new" onClick={() => (tab === "models" ? onAddModel() : notWired(`New ${kind.one}`, kind.milestone))}>
              <span className="lib-icon">
                <Plus size={22} />
              </span>
              <span className="lib-name">{tab === "models" ? "Add a model" : `New ${kind.one}`}</span>
            </button>
            {items.map((e) => (
              <div
                key={e.name}
                className="lib-item"
                tabIndex={0}
                title={view === "grid" ? e.description : undefined}
                onDoubleClick={() => open(e)}
                onContextMenu={(ev) => openMenu(ev, menu(e))}
                onKeyDown={(ev) => {
                  if (ev.key === "Enter") open(e);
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
