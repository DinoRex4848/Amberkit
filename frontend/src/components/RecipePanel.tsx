import { useShortcuts } from "../lib/shortcuts";
import { memo, useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { ArrowDown, ArrowUp, CircleAlert, Copy, Download, FileCode, FolderOpen, Gauge, GripVertical, Plus, Power, Save, SaveAll, Settings2, Trash2 } from "lucide-react";
import { isChanged, savedOf } from "../lib/recipes";
import { layerControls } from "../lib/layerControls";
import { isMenuKey, useMenu, type MenuItem } from "../lib/menu";
import { uiZoom } from "../lib/appearance";
import { trackPointer } from "../lib/pointer";
import { activeBuild, hasEngine, sizeText } from "../lib/engines";
import { useProgress } from "../lib/progress";
import type { FilterEntry, Group, Layer, LayerSetting, Model, ModelsInfo, QueueItem, Recipe, RecipeEntry, RuntimeStatus } from "../lib/types";

/** Help texts of the layer kinds that are part of Amberkit (the same as core/recipes.py: LAYER_KINDS). */
const MODEL_HELP = "Upscales with an AI model. The engine for it is built on this computer the first time.";
const RECOVER_HELP =
  "Mixes the brightness of the picture before the model back into the result, which softens over-sharpened texture. 0 removes this layer from the job.";

const CUSTOM_CODE = "# The picture arrives as clip.\nclip = clip\n";
const CUSTOM_HELP =
  "Your own VapourSynth script. It gets the picture as clip and leaves its result in clip; core and vs are there as usual. Double-click to edit it.";

const newId = (kind: string) => `${kind}-${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`;

/** The card text of a filter layer: its first setting's value. */
function filterSummary(layer: Layer): string {
  const s = layer.settings[0];
  if (!s) return layer.category ?? "";
  if (s.kind === "toggle") return s.value ? "On" : "Off";
  if (s.kind === "choice") return s.options?.find((o) => o.value === s.value)?.label ?? String(s.value);
  return String(s.value);
}
import { Dot, Eyebrow, Select, Slider, Switch, Tag } from "./controls";

/** The preview, with no layer picked. Video layers and the encoder share the preview. */
export const PREVIEW: RecipeSel = { part: "video", id: "" };

export type RecipeSel =
  | { part: "video"; id: string }
  | { part: "script"; id: string }
  | { part: "encode" }
  | { part: "tracks" }
  | { part: "metadata" }
  | { part: "output" };

function PartHeader({
  kind,
  label,
  on,
  onToggle,
  onOpen,
  active,
  openTitle,
  onMenu,
}: {
  kind: string;
  label: string;
  /** Right-click on the heading. */
  onMenu?: (e: React.MouseEvent) => void;
  on?: boolean;
  onToggle?: (on: boolean) => void;
  /** Makes the heading a button, for example to show the preview. */
  onOpen?: () => void;
  active?: boolean;
  openTitle?: string;
}) {
  return (
    <div className="part-head" onContextMenu={onMenu}>
      <Dot kind={kind} />
      {onOpen ? (
        <button className={active ? "part-link on" : "part-link"} onClick={onOpen} title={openTitle} aria-pressed={active}>
          <Eyebrow>{label}</Eyebrow>
        </button>
      ) : (
        <Eyebrow>{label}</Eyebrow>
      )}
      <span className="grow" />
      {onToggle && <Switch on={!!on} onChange={onToggle} label={`${on ? "Turn off" : "Turn on"} ${label.toLowerCase()}`} />}
    </div>
  );
}

function Card({
  selected,
  open,
  off,
  onClick,
  grip,
  title,
  summary,
  toggle,
  children,
  layerId,
  dragging,
  dragStyle,
  onDragHandle,
  onMenu,
  onOpen,
}: {
  selected: boolean;
  open?: boolean;
  off?: boolean;
  onClick: () => void;
  grip?: boolean;
  title: string;
  summary?: string;
  toggle?: ReactNode;
  children?: ReactNode;
  layerId?: string;
  dragging?: boolean;
  dragStyle?: CSSProperties;
  /** Pointer down on the card's header strip: may start a reorder drag. */
  onDragHandle?: (e: React.PointerEvent) => void;
  onMenu?: (e: React.MouseEvent | React.KeyboardEvent) => void;
  onOpen?: () => void;
}) {
  return (
    <div
      className={`card${selected ? " sel" : ""}${open ? " open" : ""}${off ? " off" : ""}${dragging ? " dragging" : ""}`}
      data-layer={layerId}
      style={dragStyle}
      tabIndex={0}
      onClick={onClick}
      onDoubleClick={(e) => {
        if (onOpen && !(e.target as HTMLElement).closest(".card-body, .switch")) onOpen();
      }}
      onContextMenu={onMenu}
      onKeyDown={(e) => {
        if (e.target !== e.currentTarget) return;
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onClick();
        } else if (onMenu && isMenuKey(e)) onMenu(e);
      }}
    >
      <div className={onDragHandle ? "card-head draggable" : "card-head"} onPointerDown={onDragHandle}>
        {grip && <GripVertical size={13} className="grip" aria-hidden="true" />}
        <span className={summary && !open ? "card-title" : "card-title fill"}>{title}</span>
        {summary && !open && <span className="card-summary">{summary}</span>}
        {toggle}
      </div>
      {open && children && (
        <div className="card-body" onClick={(e) => e.stopPropagation()}>
          {children}
        </div>
      )}
    </div>
  );
}

/** Memoized: it only re-renders when the recipe, selection, models or runtime change. */
export const RecipePanel = memo(function RecipePanel({
  group,
  groupCount,
  fileCount,
  recipes,
  onLoadRecipe,
  onSaveRecipe,
  onImportRecipe,
  onOpenRecipes,
  selection,
  onSelect,
  onChange,
  models,
  onAddModel,
  onBuildEngine,
  queue,
  filters,
  onEditScript,
  onSaveFilter,
  trackSummaries,
  size,
  runtime,
  encodePreview = false,
  onEncodePreview,
  onEncodeBenchmark,
}: {
  /** Open the encoder benchmark (right-click the Encode card). */
  onEncodeBenchmark?: () => void;
  /** Preview Encode: whether the preview shows frames after the encoder. */
  encodePreview?: boolean;
  onEncodePreview?: (on: boolean) => void;
  group: Group;
  groupCount: number;
  fileCount: number;
  recipes: RecipeEntry[];
  onLoadRecipe: (id: string) => void;
  /** Save over the user's own recipe, or ask for a name (built-in, never saved, or "save as"). */
  onSaveRecipe: (saveAs: boolean) => void;
  onImportRecipe: () => void;
  onOpenRecipes: () => void;
  selection: RecipeSel;
  onSelect: (s: RecipeSel) => void;
  /** Changes are functions of the latest recipe, so two quick edits never undo each other. */
  onChange: (fn: (r: Recipe) => Recipe) => void;
  models: ModelsInfo;
  onAddModel: () => Promise<string | null>;
  onBuildEngine: (model: string, width: number, height: number) => void;
  queue: QueueItem[];
  filters: FilterEntry[];
  /** Open a VS filter layer's script in the center. */
  onEditScript: (layerId: string) => void;
  /** Save a VS filter layer as a new filter of the user's own. */
  onSaveFilter: (layerId: string) => void;
  /** Live summaries for the Tracks and Metadata cards, from what is set in their editors. */
  trackSummaries?: { tracks: string; metadata: string };
  /** Picture size of the selected source, for the engine status. */
  size?: [number, number];
  runtime: RuntimeStatus | null;
}) {
  const { keys, hint } = useShortcuts();
  const { openMenu } = useMenu();
  const [openId, setOpenId] = useState<string | null>(selection.part === "video" ? selection.id || null : null);
  // Reordering video layers: a pointer drag on a card's header strip. The card
  // follows the pointer up and down only, stays inside the layer list, turns
  // see-through, and a line shows where it will land.
  const [drag, setDrag] = useState<{ id: string; dy: number; target: number; lineY: number; moved: boolean } | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const justDragged = useRef(false);
  const recipe = group.recipe;
  const layers = recipe.video.layers;
  // A layer picked from elsewhere (the Library adding a filter) opens too.
  const pickedLayer = selection.part === "video" ? selection.id : "";
  useEffect(() => {
    if (pickedLayer) setOpenId(pickedLayer);
  }, [pickedLayer]);

  const setLayers = (fn: (list: Layer[]) => Layer[]) =>
    onChange((r) => ({ ...r, video: { ...r.video, layers: fn(r.video.layers) } }));
  const setLayer = (id: string, patch: Partial<Layer>) =>
    setLayers((list) => list.map((l) => (l.id === id ? { ...l, ...patch } : l)));

  const startDrag = (id: string, e: React.PointerEvent) => {
    if (e.button !== 0 || (e.target as HTMLElement).closest(".switch") || !listRef.current) return;
    const list = listRef.current;
    const z = uiZoom();
    const top = list.getBoundingClientRect().top;
    // Card positions within the list, in unzoomed CSS pixels.
    const boxes = [...list.querySelectorAll<HTMLElement>("[data-layer]")].map((el) => {
      const r = el.getBoundingClientRect();
      return { id: el.dataset.layer!, top: (r.top - top) / z, bottom: (r.bottom - top) / z };
    });
    const me = boxes.find((b) => b.id === id);
    if (!me) return;
    const others = boxes.filter((b) => b.id !== id);
    const listHeight = list.getBoundingClientRect().height / z;
    const startY = e.clientY;
    const grabY = (e.clientY - top) / z; // where in the list the pointer started
    const original = boxes.indexOf(me);
    let state = { id, dy: 0, target: original, lineY: 0, moved: false };

    const move = (ev: PointerEvent) => {
      const raw = (ev.clientY - startY) / z;
      if (!state.moved && Math.abs(raw) < 4) return; // a click, not a drag
      // Keep the card inside the list.
      const dy = Math.max(-me.top, Math.min(listHeight - me.bottom, raw));
      // The landing spot follows the pointer, not the card's center: a tall, open
      // card's center could never pass its neighbors' while kept in the list.
      const pointer = Math.max(0, Math.min(listHeight, grabY + raw));
      const target = others.filter((b) => (b.top + b.bottom) / 2 < pointer).length;
      const lineY = target < others.length ? others[target].top - 3 : others[others.length - 1].bottom + 3;
      state = { id, dy, target, lineY, moved: true };
      setDrag(state);
    };
    // Released: drop the card where the line is. Canceled or Escape: put it back.
    const finish = (commit: boolean) => {
      window.removeEventListener("keydown", key, true);
      if (state.moved) {
        justDragged.current = true; // swallow the click that ends the drag
        window.setTimeout(() => (justDragged.current = false), 0);
        const target = state.target;
        if (commit && target !== original) {
          setLayers((list) => {
            const item = list.find((l) => l.id === id);
            if (!item) return list;
            const rest = list.filter((l) => l.id !== id);
            return [...rest.slice(0, target), item, ...rest.slice(target)];
          });
        }
      }
      setDrag(null);
    };
    const stop = trackPointer(move, finish, "dragging-layer");
    const key = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        ev.preventDefault();
        ev.stopPropagation();
        stop();
      }
    };
    window.addEventListener("keydown", key, true);
  };

  const shiftLayer = (id: string, by: number) =>
    setLayers((current) => {
      const list = [...current];
      const i = list.findIndex((l) => l.id === id);
      const j = i + by;
      if (i < 0 || j < 0 || j >= list.length) return current;
      [list[i], list[j]] = [list[j], list[i]];
      return list;
    });

  // What double-click and "Edit" do for each kind of layer.
  const editLayer = (layer: Layer) => (layer.type === "filter" ? onEditScript(layer.id) : setOpenId(layer.id));

  const addLayer = (layer: Layer) => {
    setLayers((list) => [...list, layer]);
    onSelect({ part: "video", id: layer.id });
    setOpenId(layer.id);
  };
  const addMenu = (e: React.MouseEvent | React.KeyboardEvent): void => {
    const categories = [...new Set(filters.map((f) => f.category || "Other"))];
    openMenu(e, [
      { heading: "Add a layer" },
      {
        label: "Model",
        icon: <Plus size={14} />,
        onSelect: () =>
          addLayer({ id: newId("model"), type: "model", title: "Model", summary: "", enabled: true, settings: [], help: MODEL_HELP, model: models.models[0]?.id ?? "" }),
      },
      {
        label: "Recover Detail",
        icon: <Plus size={14} />,
        onSelect: () =>
          addLayer({
            id: newId("recover"),
            type: "recover",
            title: "Recover Detail",
            summary: "",
            enabled: true,
            settings: [{ id: "amount", label: "Amount", kind: "number", min: 0, max: 100, step: 1, value: 20 }],
            help: RECOVER_HELP,
          }),
      },
      ...categories.flatMap((cat) => [
        { separator: true } as MenuItem,
        { heading: cat } as MenuItem,
        ...filters
          .filter((f) => (f.category || "Other") === cat)
          .map((f) => ({
            label: f.name,
            icon: <FileCode size={14} />,
            onSelect: () => addLayer({ ...f.layer, id: newId("filter"), settings: f.layer.settings.map((s) => ({ ...s })) }),
          })),
      ]),
      { separator: true },
      {
        label: "Custom script…",
        icon: <FileCode size={14} />,
        onSelect: () => {
          const id = newId("script");
          addLayer({ id, type: "filter", filter: "", title: "Custom script", category: "Custom", summary: "", enabled: true, settings: [], help: CUSTOM_HELP, code: CUSTOM_CODE, requires: [], format: "any", keeps_size: false, bypass: "" });
          onEditScript(id);
        },
      },
    ]);
  };

  const layerMenu = (layer: Layer, index: number): MenuItem[] => [
    { heading: layer.title },
    layer.type === "filter"
      ? { label: "Edit VS filter…", icon: <FileCode size={14} />, keys: "Double-click", onSelect: () => editLayer(layer) }
      : { label: layer.type === "model" ? "Choose model…" : "Settings", icon: <Settings2 size={14} />, keys: "Double-click", onSelect: () => editLayer(layer) },
    { label: layer.enabled ? "Turn off" : "Turn on", icon: <Power size={14} />, keys: keys.toggle_layer, onSelect: () => setLayer(layer.id, { enabled: !layer.enabled }) },
    { separator: true },
    { label: "Move up", icon: <ArrowUp size={14} />, keys: keys.layer_up, disabled: index === 0, onSelect: () => shiftLayer(layer.id, -1) },
    { label: "Move down", icon: <ArrowDown size={14} />, keys: keys.layer_down, disabled: index === layers.length - 1, onSelect: () => shiftLayer(layer.id, 1) },
    {
      label: "Duplicate",
      icon: <Copy size={14} />,
      onSelect: () => {
        const copy = { ...layer, id: `${layer.id}-${Date.now().toString(36)}`, settings: layer.settings.map((x) => ({ ...x })) };
        setLayers((list) => {
          const at = list.findIndex((l) => l.id === layer.id) + 1;
          return [...list.slice(0, at), copy, ...list.slice(at)];
        });
      },
    },
    ...(layer.type === "filter"
      ? [{ label: "Save as a new VS filter…", icon: <Save size={14} />, onSelect: () => onSaveFilter(layer.id) }]
      : []),
    { separator: true },
    { label: "Remove from recipe", icon: <Trash2 size={14} />, danger: true, onSelect: () => setLayers((list) => list.filter((l) => l.id !== layer.id)) },
  ];

  const activeLayers = recipe.video.enabled && layers.some((l) => l.enabled);
  const copyBlocked = !recipe.encode.enabled && activeLayers;
  const encodeMenu = (e: React.MouseEvent | React.KeyboardEvent) =>
    openMenu(e, [
      { label: "Open the encode settings", icon: <Settings2 size={14} />, onSelect: () => onSelect({ part: "encode" }) },
      {
        label: recipe.encode.enabled ? "Benchmark the encoder…" : "Benchmark the encoder… (Encode is off)",
        icon: <Gauge size={14} />,
        disabled: !recipe.encode.enabled || !onEncodeBenchmark,
        onSelect: () => onEncodeBenchmark?.(),
      },
    ]);
  const saved = savedOf(recipe, recipes);
  const changed = isChanged(recipe, recipes);
  // The recipe in use heads the list; when it has changes, the list says so.
  const current = saved && !changed ? saved.id : "__current__";
  const recipeOptions = [
    ...(current === "__current__" ? [{ value: "__current__", label: `${recipe.name}${saved ? " (changed)" : " (not saved)"}` }] : []),
    ...recipes.map((r) => ({ value: r.id, label: r.name })),
  ];
  const saveMenu = (e: React.MouseEvent | React.KeyboardEvent): void =>
    openMenu(e, [
      { heading: "Recipe" },
      { label: saved && !saved.builtin ? `Save “${saved.name}”` : "Save…", icon: <Save size={14} />, keys: keys.save_recipe, onSelect: () => onSaveRecipe(false) },
      { label: "Save as a new recipe…", icon: <SaveAll size={14} />, onSelect: () => onSaveRecipe(true) },
      { separator: true },
      { label: "Import a recipe file…", icon: <Download size={14} />, onSelect: onImportRecipe },
      { label: "Open recipes folder", icon: <FolderOpen size={14} />, onSelect: onOpenRecipes },
    ]);

  return (
    <aside className="pane right" aria-label="Recipe">
      <div className="right-head">
        <div className="pane-head">
          <Eyebrow>RECIPE</Eyebrow>
          <span className="row-gap">
            {groupCount > 1 && <Tag kind={`kind-${group.kind}`}>GROUP {group.id}</Tag>}
            <Tag>
              {fileCount} FILE{fileCount === 1 ? "" : "S"}
            </Tag>
          </span>
        </div>
        <div className="recipe-select">
          <Select
            wide
            label="Recipe"
            value={current}
            options={recipeOptions}
            onChange={(v) => v !== current && v !== "__current__" && onLoadRecipe(v)}
          />
          <button
            className={changed ? "btn icon-only changed" : "btn icon-only"}
            title={`${changed ? "Save the changes" : "Save recipe"}${hint("save_recipe")}. Right-click for more`}
            aria-label="Save recipe"
            onClick={() => onSaveRecipe(false)}
            onContextMenu={saveMenu}
            onKeyDown={(e) => isMenuKey(e) && saveMenu(e)}
          >
            <Save size={14} />
          </button>
        </div>
      </div>

      <div className="right-body">
        <section className={recipe.video.enabled ? "part" : "part part-off"}>
          <PartHeader
            kind="kind-video"
            label="VIDEO LAYERS"
            onOpen={() => onSelect(PREVIEW)}
            active={selection.part === "video"}
            openTitle="Show the preview"
            on={recipe.video.enabled}
            onToggle={(on) => onChange((r) => ({ ...r, video: { ...r.video, enabled: on } }))}
          />
          <div className="layer-list" ref={listRef}>
          {drag?.moved && drag.target !== layers.findIndex((l) => l.id === drag.id) && (
            <div className="drop-line" style={{ top: drag.lineY }} aria-hidden="true" />
          )}
          {layers.map((layer, index) => {
            const open = openId === layer.id;
            const isDragged = drag?.moved && drag.id === layer.id;
            const value = layer.settings[0]?.value;
            const controls = layerControls(layer);
            const chosen = layer.type === "model" ? models.models.find((m) => m.id === layer.model) : undefined;
            const summary =
              layer.type === "recover"
                ? String(value)
                : layer.type === "model"
                  ? chosen
                    ? `${chosen.name} · ${chosen.scale}×`
                    : "Choose a model"
                  : layer.type === "filter"
                    ? filterSummary(layer)
                    : layer.summary;
            return (
              <Card
                key={layer.id}
                grip
                selected={(selection.part === "video" || selection.part === "script") && selection.id === layer.id}
                open={open}
                off={!layer.enabled}
                title={layer.title}
                summary={summary}
                onClick={() => {
                  if (justDragged.current) return;
                  onSelect({ part: "video", id: layer.id });
                  setOpenId(open ? null : layer.id);
                }}
                layerId={layer.id}
                dragging={isDragged}
                dragStyle={isDragged ? { transform: `translateY(${drag!.dy}px)` } : undefined}
                onDragHandle={(e) => startDrag(layer.id, e)}
                onOpen={() => editLayer(layer)}
                onMenu={(e) => {
                  onSelect({ part: "video", id: layer.id });
                  openMenu(e, layerMenu(layer, index));
                }}
                toggle={
                  <Switch
                    on={layer.enabled}
                    onChange={(on) => setLayer(layer.id, { enabled: on })}
                    label={`${layer.enabled ? "Turn off" : "Turn on"} ${layer.title}`}
                  />
                }
              >
                {controls.settings.map((s) => (
                  <LayerControl
                    key={s.id}
                    setting={s}
                    onChange={(v) =>
                      setLayer(layer.id, { settings: layer.settings.map((x) => (x.id === s.id ? { ...x, value: v } : x)) })
                    }
                  />
                ))}
                {layer.untrusted && (
                  <div className="msg msg-warn">
                    <CircleAlert size={14} />
                    <span>This script came in a file and has not run on this computer. Open it with Edit script and read it before trusting it.</span>
                  </div>
                )}
                {layer.missing && (
                  <div className="msg msg-danger">
                    <CircleAlert size={14} />
                    <span>The VS filter {layer.filter} is not installed, so this layer has no script. Import the filter, or remove the layer.</span>
                  </div>
                )}
                {layer.type === "filter" && (
                  <div className="row-gap">
                    <button className="btn small" onClick={() => onEditScript(layer.id)}>
                      <FileCode size={13} /> Edit script
                    </button>
                  </div>
                )}
                {layer.type === "model" && (
                  <div className="model-pick">
                    <Select
                      label="Model"
                      value={layer.model ?? ""}
                      options={
                        models.models.length
                          ? models.models.map((m) => ({ value: m.id, label: `${m.name} · ${m.scale}×` }))
                          : [{ value: "", label: "No models yet" }]
                      }
                      onChange={(id) => setLayer(layer.id, { model: id })}
                    />
                    <button
                      className="btn icon-only"
                      title="Add a model (.onnx, .pth or .safetensors)"
                      aria-label="Add a model"
                      onClick={async () => {
                        const id = await onAddModel();
                        if (id) setLayer(layer.id, { model: id });
                      }}
                    >
                      <Plus size={14} />
                    </button>
                  </div>
                )}
                {layer.type === "model" && chosen && size && (
                  <EngineStatus model={chosen} size={size} queue={queue} onBuild={() => onBuildEngine(chosen.id, size[0], size[1])} />
                )}
                <p className="help">{controls.help}</p>
              </Card>
            );
          })}
          </div>
          <button className="add-btn" onClick={addMenu} onKeyDown={(e) => isMenuKey(e) && addMenu(e)}>
            <Plus size={13} /> Add layer
          </button>
        </section>

        <section className={recipe.tracks.enabled ? "part" : "part part-off"}>
          <PartHeader
            kind="kind-tracks"
            label="TRACKS"
            onOpen={() => onSelect(selection.part === "tracks" ? PREVIEW : { part: "tracks" })}
            active={selection.part === "tracks"}
            openTitle="Choose audio, subtitles, fonts, chapters, and cover art"
            on={recipe.tracks.enabled}
            onToggle={(on) => onChange((r) => ({ ...r, tracks: { ...r.tracks, enabled: on } }))}
          />
          <Card
            selected={selection.part === "tracks"}
            title={recipe.tracks.enabled ? "Audio & subtitles" : "Copy tracks as they are"}
            summary={recipe.tracks.enabled ? (trackSummaries?.tracks ?? "All kept") : undefined}
            onClick={() => onSelect(selection.part === "tracks" ? PREVIEW : { part: "tracks" })}
          />
        </section>

        <section className={recipe.encode.enabled ? "part" : "part part-off"}>
          <PartHeader
            kind="kind-encode"
            label="ENCODE"
            onOpen={() => onSelect(selection.part === "encode" ? PREVIEW : { part: "encode" })}
            active={selection.part === "encode"}
            openTitle="Open the encode settings"
            on={recipe.encode.enabled}
            onToggle={(on) => onChange((r) => ({ ...r, encode: { ...r.encode, enabled: on } }))}
            onMenu={encodeMenu}
          />
          <Card
            onMenu={encodeMenu}
            selected={selection.part === "encode"}
            title={recipe.encode.enabled ? recipe.encode.title : "Copy video as it is"}
            summary={recipe.encode.enabled ? recipe.encode.summary : undefined}
            onClick={() => onSelect(selection.part === "encode" ? PREVIEW : { part: "encode" })}
          />
          {recipe.encode.enabled && onEncodePreview && (
            <div className="encode-preview" title="Show frames in the preview after the encoder, with its bitrate. Each frame is encoded with these settings, which takes a moment.">
              <span>Preview Encode</span>
              <Switch on={encodePreview} onChange={onEncodePreview} label="Preview Encode" />
            </div>
          )}
          {copyBlocked && (
            <div className="msg msg-warn">
              <CircleAlert size={14} />
              <span>Video can only be copied as it is when no video layers are on. Turn the layers off, or turn encoding back on.</span>
            </div>
          )}
        </section>

        <section className={recipe.metadata.enabled ? "part" : "part part-off"}>
          <PartHeader
            kind="kind-tracks"
            label="METADATA"
            onOpen={() => onSelect(selection.part === "metadata" ? PREVIEW : { part: "metadata" })}
            active={selection.part === "metadata"}
            openTitle="Open the output names and titles"
            on={recipe.metadata.enabled}
            onToggle={(on) => onChange((r) => ({ ...r, metadata: { ...r.metadata, enabled: on } }))}
          />
          <Card
            selected={selection.part === "metadata"}
            title={recipe.metadata.enabled ? "Episode names" : "Keep the source's names"}
            summary={recipe.metadata.enabled ? (trackSummaries?.metadata ?? "Unchanged") : undefined}
            onClick={() => onSelect(selection.part === "metadata" ? PREVIEW : { part: "metadata" })}
          />
        </section>

        <section className="part">
          <PartHeader
            kind="muted"
            label="OUTPUT"
            onOpen={() => onSelect(selection.part === "output" ? PREVIEW : { part: "output" })}
            active={selection.part === "output"}
            openTitle="Open the output settings"
          />
          <Card
            selected={selection.part === "output"}
            title={recipe.output.in_place ? "Edit the files in place" : recipe.output.video_only ? `${recipe.output.container} · video only` : recipe.output.container}
            summary={recipe.output.folder ? recipe.output.folder.split(/[\\/]/).slice(-2).join("/") : "Beside the source"}
            onClick={() => onSelect(selection.part === "output" ? PREVIEW : { part: "output" })}
          />
        </section>
      </div>

      <div className="right-foot" title={runtime?.problems.join("\n") || undefined}>
        <Dot kind={!runtime ? "dim" : runtime.problems.length ? "warn" : "ok"} />
        <span>
          {!runtime
            ? "Checking the runtime…"
            : runtime.problems.length
              ? runtime.problems[0]
              : `${runtime.gpu} · TensorRT ${runtime.tensorrt} · VapourSynth ${runtime.vapoursynth}`}
        </span>
      </div>
    </aside>
  );
});

/** One setting of a layer: a slider, a switch or a list, as its filter declares. */
function LayerControl({ setting: s, onChange }: { setting: LayerSetting; onChange: (v: number | boolean | string) => void }) {
  if (s.kind === "toggle")
    return (
      <div className="layer-toggle" title={s.help}>
        <span>{s.label}</span>
        <Switch on={Boolean(s.value)} onChange={onChange} label={s.label} />
      </div>
    );
  if (s.kind === "choice")
    return (
      <div className="layer-choice" title={s.help}>
        <span>{s.label}</span>
        <Select label={s.label} value={String(s.value)} options={s.options ?? []} onChange={onChange} />
      </div>
    );
  return <Slider label={s.label} min={s.min} max={s.max} step={s.step} value={Number(s.value)} onChange={onChange} title={s.help} />;
}

/** Whether the chosen model's engine exists for the selected file's size, is being built, or will be. */
function EngineStatus({ model, size, queue, onBuild }: { model: Model; size: [number, number]; queue: QueueItem[]; onBuild: () => void }) {
  const live = useProgress();
  const building = activeBuild(queue, model.id, size);
  const at = sizeText(size[0], size[1]);
  if (hasEngine(model, size))
    return (
      <div className="engine-status ok">
        <Dot kind="ok" /> Engine ready for {at}
      </div>
    );
  if (building) {
    const detail = building.state === "running" ? (live.jobs[building.id]?.detail ?? building.detail) : "Waiting in the queue";
    return (
      <div className="engine-status busy">
        <Dot kind="accent" /> Building the engine for {at}: {detail}
      </div>
    );
  }
  return (
    <div className="engine-status">
      <Dot kind="dim" />
      <span className="grow">No engine for {at} yet. It is built before the first job, once. That takes a few minutes.</span>
      <button className="btn small" onClick={onBuild}>
        Build now
      </button>
    </div>
  );
}
