import { useCallback, useRef, useState } from "react";
import { BottomPanel } from "../components/BottomPanel";
import { EncodeEditor } from "../components/EncodeEditor";
import { OutputEditor, TracksEditor } from "../components/PartEditors";
import { PreviewStage, type CompareMode } from "../components/PreviewStage";
import { RecipePanel, type RecipeSel } from "../components/RecipePanel";
import { SourcesPanel, type SourceSelection } from "../components/SourcesPanel";
import { uiZoom } from "../lib/appearance";
import { trackPointer } from "../lib/pointer";
import type { EncodePart, Encoder, Project, Recipe } from "../lib/types";

/** The preview keeps at least this much height; the bottom panel gives way first. */
const PREVIEW_MIN = 260;

export function WorkView({
  project,
  setProject,
  defaultCompare,
  onAddSources,
  selection,
  onSelection,
  onTick,
  encoders,
  showEncodeRules,
  onEncodeRulesSeen,
}: {
  project: Project;
  setProject: (fn: (p: Project) => Project) => void;
  defaultCompare: CompareMode;
  onAddSources: () => void;
  selection: SourceSelection;
  onSelection: (s: SourceSelection) => void;
  onTick: (ids: string[], on: boolean) => void;
  encoders: Encoder[];
  showEncodeRules: boolean;
  onEncodeRulesSeen: () => void;
}) {
  const centre = useRef<HTMLElement>(null);
  // Start on the first switched-on layer with settings, so the recipe shows an open card.
  const [sel, setSel] = useState<RecipeSel>(() => ({
    part: "video",
    id: project.groups[0]?.recipe.video.layers.find((l) => l.enabled && l.settings.length)?.id ?? "",
  }));
  const [mode, setMode] = useState<CompareMode>(defaultCompare);
  const [bottomHeight, setBottomHeight] = useState(230);
  const [collapsed, setCollapsed] = useState(false);

  const source = project.sources.find((s) => s.id === selection.focus) ?? project.sources[0];
  const group = project.groups.find((g) => g.id === source.group) ?? project.groups[0];
  const fileCount = project.sources.filter((s) => s.group === group.id).length;

  // Edits are functions of the latest recipe, so a slow reply or two quick
  // clicks never undo one another. Stable, so the memoised panels stay put.
  const groupId = group.id;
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

  let editor;
  if (sel.part === "tracks")
    editor = (
      <TracksEditor
        project={project}
        group={group.id}
        onToggleKeep={(layout, track, keep) =>
          setProject((p) => ({
            ...p,
            layouts: p.layouts.map((l) =>
              l.id === layout ? { ...l, tracks: l.tracks.map((t) => (t.id === track ? { ...t, keep } : t)) } : l,
            ),
          }))
        }
      />
    );
  else if (sel.part === "output") editor = <OutputEditor recipe={group.recipe} />;
  else if (sel.part === "encode")
    editor = (
      <EncodeEditor
        encode={group.recipe.encode}
        encoders={encoders}
        onChange={setEncode}
        showRules={showEncodeRules}
        onRulesSeen={onEncodeRulesSeen}
      />
    );
  else editor = <PreviewStage preview={project.preview} sourceName={source.name} mode={mode} onMode={setMode} />;

  return (
    <div className="work">
      <SourcesPanel project={project} selection={selection} onSelection={onSelection} onTick={onTick} onAdd={onAddSources} />
      <section
        className="centre"
        ref={centre}
        style={{ gridTemplateRows: `minmax(${PREVIEW_MIN}px, 1fr) ${collapsed ? "auto" : `minmax(43px, ${bottomHeight}px)`}` }}
      >
        {editor}
        <BottomPanel project={project} collapsed={collapsed} onCollapse={setCollapsed} onResizeStart={startResize} />
      </section>
      <RecipePanel
        group={group}
        groupCount={project.groups.length}
        fileCount={fileCount}
        recipes={project.recipes}
        selection={sel}
        onSelect={setSel}
        onChange={setRecipe}
        engine={project.engine}
      />
    </div>
  );
}
