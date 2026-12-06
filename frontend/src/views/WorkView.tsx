import { useCallback, useEffect, useRef, useState } from "react";
import { BottomPanel } from "../components/BottomPanel";
import { EncodeEditor } from "../components/EncodeEditor";
import { EncodeBenchmarkDialog } from "../components/EncodeBenchmarkDialog";
import { MetadataEditor, OutputEditor, TracksEditor } from "../components/PartEditors";
import { PreviewStage, type CompareMode } from "../components/PreviewStage";
import { PREVIEW, RecipePanel, type RecipeSel } from "../components/RecipePanel";
import { ScriptEditor } from "../components/ScriptEditor";
import { api, type ApiError } from "../lib/api";
import { useNotify } from "../lib/notify";
import { namesOf, stem, tracksChanged } from "../lib/names";
import { SourcesPanel, type SourceSelection } from "../components/SourcesPanel";
import { uiZoom } from "../lib/appearance";
import { trackPointer } from "../lib/pointer";
import { FilePlus2, FolderOpen } from "lucide-react";
import type { AudioFormats, EncodePart, Encoder, FilterEntry, Layer, ModelsInfo, Profile, Project, QueueItem, Recipe, RecipeEntry, RuntimeStatus } from "../lib/types";

/** The preview keeps at least this much height; the bottom panel gives way first. */
const PREVIEW_MIN = 260;

// The Work view is left when another section opens; what it was showing is kept for when it comes back:
// the frame in each file (by project and file, so another project starts at its own frames), the compare
// mode, and the bottom panel's height.
const kept: { frames: Record<string, number>; mode?: CompareMode; bottomHeight: number; collapsed: boolean } = {
  frames: {},
  bottomHeight: 230,
  collapsed: false,
};

export function WorkView({
  project,
  setProject,
  defaultCompare,
  onOpenFolder,
  onAddFiles,
  onRescan,
  models,
  onAddModel,
  onBuildEngine,
  runtime,
  onJob,
  showCommands,
  selection,
  onSelection,
  onTick,
  encoders,
  audio,
  languages,
  titleService = "none",
  foldLanguages,
  showEncodeRules,
  onEncodeRulesSeen,
  recipes,
  profiles,
  onLoadRecipe,
  onSaveRecipe,
  onImportRecipe,
  onOpenRecipes,
  onApplyProfile,
  onSaveProfile,
  filters,
  onSaveFilter,
  onUnlink,
  onMoveToGroup,
  onRemove,
  queuePaused,
  encodePreview,
  onEncodePreview,
}: {
  project: Project;
  setProject: (fn: (p: Project) => Project) => void;
  defaultCompare: CompareMode;
  onOpenFolder: () => void;
  onAddFiles: () => void;
  onRescan: () => void;
  models: ModelsInfo;
  onAddModel: () => Promise<string | null>;
  onBuildEngine: (model: string, width: number, height: number) => void;
  runtime: RuntimeStatus | null;
  onJob: (action: "cancel" | "remove" | "clear" | "show" | "rerun" | "pause" | "resume", job?: QueueItem) => void;
  showCommands: boolean;
  selection: SourceSelection;
  onSelection: (s: SourceSelection) => void;
  onTick: (ids: string[], on: boolean) => void;
  encoders: Encoder[];
  /** Formats an audio track can be converted to in Tracks. */
  audio?: AudioFormats;
  /** Track languages for Tracks. */
  languages: { code: string; name: string }[];
  /** Settings > Metadata > Title lookup service: "none", "tvmaze" or "tmdb". */
  titleService?: string;
  /** Settings > Tracks: fold away audio or subtitles in languages not preferred. */
  foldLanguages?: { audio: boolean; subtitles: boolean };
  showEncodeRules: boolean;
  onEncodeRulesSeen: () => void;
  recipes: RecipeEntry[];
  profiles: Profile[];
  onLoadRecipe: (group: string, id: string) => void;
  onSaveRecipe: (group: string, saveAs: boolean) => void;
  onImportRecipe: () => void;
  onOpenRecipes: () => void;
  onApplyProfile: (group: string, id: string) => void;
  onSaveProfile: (group: string) => void;
  filters: FilterEntry[];
  /** Save a filter layer's script: over the user's saved filter (update), or as a new one. */
  onSaveFilter: (group: string, layerId: string, update: boolean) => void;
  onUnlink: (ids: string[]) => void;
  onMoveToGroup: (ids: string[], group: string) => void;
  onRemove: (ids: string[]) => void;
  queuePaused: boolean;
  /** Preview Encode (asked about in App, which owns the prompts). */
  encodePreview: boolean;
  onEncodePreview: (on: boolean) => void;
}) {
  const notify = useNotify();
  const centre = useRef<HTMLElement>(null);
  // Start on the first switched-on layer with settings, so the recipe shows an open card.
  const [sel, setSel] = useState<RecipeSel>(() => ({
    part: "video",
    id: project.groups[0]?.recipe.video.layers.find((l) => l.enabled && l.settings.length)?.id ?? "",
  }));
  const [mode, setMode] = useState<CompareMode>(() => kept.mode ?? defaultCompare);
  // Where the preview is in each file, so going back to a file (or to Work) finds the same frame.
  const [frames, setFrames] = useState<Record<string, number>>(() => kept.frames);
  const [bottomHeight, setBottomHeight] = useState(() => kept.bottomHeight);
  const [collapsed, setCollapsed] = useState(() => kept.collapsed);
  const [benchOpen, setBenchOpen] = useState(false);
  useEffect(() => {
    Object.assign(kept, { frames, mode, bottomHeight, collapsed });
  }, [frames, mode, bottomHeight, collapsed]);

  const source = project.sources.find((s) => s.id === selection.focus) ?? project.sources[0];
  const group = project.groups.find((g) => g.id === source?.group) ?? project.groups[0];
  const fileCount = project.sources.filter((s) => s.group === group.id).length;
  const groupFiles = project.sources.filter((s) => s.group === group.id);
  // Tracks left out, counted once per layout (its files share an arrangement in this group).
  const leftOut = project.layouts
    .map((l) => groupFiles.find((s) => s.layout === l.id))
    .reduce((n, s) => n + (s?.tracks ?? []).filter((c) => !c.keep).length, 0);
  const arranged = groupFiles.some((s) => tracksChanged(s, project.layouts));
  // Audio tracks converted, counted the same way.
  const converted = project.layouts
    .map((l) => groupFiles.find((s) => s.layout === l.id))
    .reduce((n, s) => n + (s?.tracks ?? []).filter((c) => c.keep && c.convert).length, 0);
  // Renamed: a name or title that differs from the source's (typing into several boxes fills them in first).
  const renamed = groupFiles.filter(
    (s) => (s.outName?.trim() && s.outName.trim() !== stem(s.name)) || (s.outTitle?.trim() && s.outTitle.trim() !== (s.title ?? "")),
  ).length;
  const trackSummaries = {
    tracks: [leftOut ? `${leftOut} left out` : arranged && !converted ? "Arranged" : converted ? "" : "All kept", converted ? `${converted} audio converted` : ""]
      .filter(Boolean)
      .join(" · "),
    metadata: renamed ? `${renamed} renamed` : "Unchanged",
  };

  // Edits are functions of the latest recipe, so a slow reply or two quick
  // clicks never undo one another. Stable, so the memoised panels stay put.
  const groupId = group.id;
  const sourceId = source?.id ?? "";
  const frameKey = `${project.path || project.folder}\u0000${sourceId}\u0000${source?.name ?? ""}`;
  const onFrame = useCallback((n: number) => setFrames((f) => ({ ...f, [frameKey]: n })), [frameKey]);
  const onTrim = useCallback(
    (trim: [number, number] | undefined) =>
      setProject((p) => ({ ...p, sources: p.sources.map((s) => (s.id === sourceId ? { ...s, trim } : s)) })),
    [setProject, sourceId],
  );
  const setRecipe = useCallback(
    (fn: (r: Recipe) => Recipe) =>
      setProject((p) => ({ ...p, groups: p.groups.map((g) => (g.id === groupId ? { ...g, recipe: fn(g.recipe) } : g)) })),
    [setProject, groupId],
  );
  const setEncode = useCallback(
    (fn: (e: EncodePart) => EncodePart) => setRecipe((r) => ({ ...r, encode: fn(r.encode) })),
    [setRecipe],
  );

  // The bottom panel is drag-resizable (the design calls for resizable preview panes),
  // but never so tall that it eats the preview: the grid keeps PREVIEW_MIN for it.
  const startResize = useCallback((e: React.PointerEvent) => {
    const startY = e.clientY;
    const start = bottomHeight;
    const z = uiZoom();
    const room = (centre.current?.getBoundingClientRect().height ?? 800) / z - PREVIEW_MIN;
    trackPointer((ev) => setBottomHeight(Math.max(120, Math.min(560, room, start - (ev.clientY - startY) / z))), undefined, "resizing");
  }, [bottomHeight]);

  const setLayer = useCallback(
    (id: string, patch: Partial<Layer>) =>
      setRecipe((r) => ({ ...r, video: { ...r.video, layers: r.video.layers.map((l) => (l.id === id ? { ...l, ...patch } : l)) } })),
    [setRecipe],
  );
  // The Encode editor's Show command: the job for the selected file, with its names and unticked tracks.
  const previewCommand = useCallback(
    () => (source ? api.previewCommand(source.id, group.recipe, namesOf([source], project.layouts)) : Promise.reject(new Error("Select a file first."))),
    [source, group.recipe, project.layouts],
  );
  const scriptLayer = sel.part === "script" ? group.recipe.video.layers.find((l) => l.id === sel.id) : undefined;

  // The Library asks for a part to be shown after using something from it.
  useEffect(() => {
    const onShow = (e: Event) => setSel((e as CustomEvent<RecipeSel>).detail);
    window.addEventListener("amberkit:show", onShow);
    return () => window.removeEventListener("amberkit:show", onShow);
  }, []);

  // E, Alt+Up and Alt+Down act on the selected layer (passed on by the app's shortcut handler).
  const layerId = sel.part === "video" || sel.part === "script" ? sel.id : "";
  useEffect(() => {
    const onShortcut = (e: Event) => {
      const id = (e as CustomEvent<string>).detail;
      if (!layerId || !["toggle_layer", "layer_up", "layer_down"].includes(id)) return;
      setRecipe((r) => {
        const layers = [...r.video.layers];
        const i = layers.findIndex((l) => l.id === layerId);
        if (i < 0) return r;
        if (id === "toggle_layer") layers[i] = { ...layers[i], enabled: !layers[i].enabled };
        else {
          const j = i + (id === "layer_up" ? -1 : 1);
          if (j < 0 || j >= layers.length) return r;
          [layers[i], layers[j]] = [layers[j], layers[i]];
        }
        return { ...r, video: { ...r.video, layers } };
      });
    };
    window.addEventListener("amberkit:shortcut", onShortcut);
    return () => window.removeEventListener("amberkit:shortcut", onShortcut);
  }, [layerId, setRecipe]);

  let editor;
  if (scriptLayer)
    editor = (
      <ScriptEditor
        key={scriptLayer.id}
        layer={scriptLayer}
        filters={filters}
        sourceName={source?.name}
        onChange={(patch) => setLayer(scriptLayer.id, "code" in patch ? { ...patch, missing: false, untrusted: false } : patch)}
        onTest={() =>
          source
            ? api.testFilter(source.id, group.recipe, scriptLayer.id).catch((e: ApiError) => ({ ok: false, message: e.message }))
            : Promise.resolve(null)
        }
        onTrust={() =>
          api
            .trustScript(scriptLayer.code ?? "")
            .then(() =>
              // The same script in any group is trusted now.
              setProject((p) => ({
                ...p,
                groups: p.groups.map((g) => ({
                  ...g,
                  recipe: {
                    ...g.recipe,
                    video: { ...g.recipe.video, layers: g.recipe.video.layers.map((l) => (l.untrusted && l.code === scriptLayer.code ? { ...l, untrusted: false } : l)) },
                  },
                })),
              })),
            )
            .catch((e: ApiError) => notify.push("danger", "Could not trust the script", e.message))
        }
        onSave={() => onSaveFilter(groupId, scriptLayer.id, true)}
        onSaveAs={() => onSaveFilter(groupId, scriptLayer.id, false)}
        onClose={() => setSel(PREVIEW)}
      />
    );
  else if (sel.part === "tracks")
    editor = (
      <TracksEditor
        project={project}
        group={group.id}
        off={!group.recipe.tracks.enabled}
        onTracks={(layout, tracks) =>
          // Every file of that layout in this group gets the arrangement; other groups keep theirs.
          setProject((p) => ({
            ...p,
            sources: p.sources.map((s) => (s.group === group.id && s.layout === layout ? { ...s, tracks } : s)),
          }))
        }
        languages={languages}
        fold={foldLanguages}
        audio={audio}
      />
    );
  else if (sel.part === "metadata")
    editor = (
      <MetadataEditor
        project={project}
        onNames={(ids, fn) =>
          setProject((p) => ({ ...p, sources: p.sources.map((s) => (ids.includes(s.id) ? { ...s, ...fn(s) } : s)) }))
        }
        group={group.id}
        ext={group.recipe.output.container === "MP4" ? "mp4" : "mkv"}
        off={!group.recipe.metadata.enabled}
        titleService={titleService}
      />
    );
  else if (sel.part === "output")
    editor = (
      <OutputEditor
        recipe={group.recipe}
        onFolder={(folder) => setRecipe((r) => ({ ...r, output: { ...r.output, folder } }))}
        onOutput={(patch) => setRecipe((r) => ({ ...r, output: { ...r.output, ...patch } }))}
      />
    );
  else if (sel.part === "encode")
    editor = (
      <EncodeEditor
        encode={group.recipe.encode}
        encoders={encoders}
        onChange={setEncode}
        showRules={showEncodeRules}
        onRulesSeen={onEncodeRulesSeen}
        profiles={profiles}
        onProfile={(id) => onApplyProfile(groupId, id)}
        onSaveProfile={() => onSaveProfile(groupId)}
        onPreview={source ? previewCommand : null}
      />
    );
  else if (!source)
    editor = (
      <div className="empty-state">
        <h2>Open a folder of videos to start</h2>
        <p className="muted">Every video in it is listed on the left. Tick the ones to process, set the recipe on the right, then press Start.</p>
        <div className="empty-actions">
          <button className="btn primary" onClick={onOpenFolder}>
            <FolderOpen size={14} /> Open folder
          </button>
          <button className="btn" onClick={onAddFiles}>
            <FilePlus2 size={14} /> Add files
          </button>
        </div>
      </div>
    );
  else
    editor = (
      <PreviewStage
        source={source}
        recipe={group.recipe}
        frame={frames[frameKey] ?? 0}
        onFrame={onFrame}
        onTrim={onTrim}
        mode={mode}
        onMode={setMode}
        gpuBusy={project.queue.some((q) => q.state === "running" && !q.convert)}
        encodePreview={encodePreview}
      />
    );

  return (
    <div className="work">
      <SourcesPanel project={project} selection={selection} onSelection={onSelection} onTick={onTick} onAdd={onAddFiles} onRescan={onRescan} onUnlink={onUnlink} onMoveToGroup={onMoveToGroup} onRemove={onRemove} />
      <section
        className="centre"
        ref={centre}
        style={{ gridTemplateRows: `minmax(${PREVIEW_MIN}px, 1fr) ${collapsed ? "auto" : `minmax(43px, ${bottomHeight}px)`}` }}
      >
        {editor}
        <BottomPanel project={project} collapsed={collapsed} onCollapse={setCollapsed} onResizeStart={startResize} onJob={onJob} showCommands={showCommands} paused={queuePaused} />
      </section>
      <RecipePanel
        encodePreview={encodePreview}
        onEncodePreview={onEncodePreview}
        onEncodeBenchmark={() => setBenchOpen(true)}
        group={group}
        groupCount={project.groups.length}
        fileCount={fileCount}
        recipes={recipes}
        onLoadRecipe={(id) => onLoadRecipe(groupId, id)}
        onSaveRecipe={(saveAs) => onSaveRecipe(groupId, saveAs)}
        onImportRecipe={onImportRecipe}
        onOpenRecipes={onOpenRecipes}
        filters={filters}
        onEditScript={(id) => setSel({ part: "script", id })}
        onSaveFilter={(id) => onSaveFilter(groupId, id, false)}
        selection={sel}
        onSelect={setSel}
        onChange={setRecipe}
        models={models}
        onAddModel={onAddModel}
        onBuildEngine={onBuildEngine}
        queue={project.queue}
        trackSummaries={trackSummaries}
        size={source?.size?.[0] ? source.size : undefined}
        runtime={runtime}
      />
      {benchOpen && (
        <EncodeBenchmarkDialog
          source={source ? { id: source.id, name: source.name } : null}
          recipe={group.recipe}
          queue={project.queue}
          onClose={() => setBenchOpen(false)}
        />
      )}
    </div>
  );
}
