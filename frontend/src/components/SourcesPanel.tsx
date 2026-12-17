import { useShortcuts } from "../lib/shortcuts";
import { memo, useEffect, useRef, type CSSProperties } from "react";
import { CheckSquare, Folder, FolderOpen, Link2, ListChecks, Plus, RefreshCw, Square, Trash2, Unlink, Users, ZoomIn } from "lucide-react";
import { isMenuKey, useMenu, type MenuItem } from "../lib/menu";
import { api } from "../lib/api";
import { useNotify } from "../lib/notify";
import { useProgress } from "../lib/progress";
import { trimNotice } from "../lib/timeline";
import type { Group, Project, Source } from "../lib/types";
import { Checkbox, Eyebrow, Tag } from "./controls";

/** Live percentage: its own component, so a progress tick re-renders only this. */
function Running({ s }: { s: Source }) {
  const live = useProgress().sources[s.id];
  return <span className="src-status run num">{Math.floor(live ?? s.progress)}%</span>;
}

/** Background indexing (so the preview can jump to any frame), shown while it runs on this file. */
function Indexing({ s }: { s: Source }) {
  const live = useProgress().index[s.id] ?? s.index ?? -1;
  if (live <= 0 || live >= 100) return null;
  return (
    <span className="src-status num" title="Indexing in the background, so the preview can jump to any frame">
      Indexing {live}%
    </span>
  );
}

function status(s: Source) {
  switch (s.status) {
    case "done":
      return <span className="src-status ok">Done</span>;
    case "running":
      return <Running s={s} />;
    case "queued":
      return <span className="src-status">Queued</span>;
    case "failed":
      return <span className="src-status danger">Failed</span>;
    default:
      return <Indexing s={s} />;
  }
}

export interface SourceSelection {
  /** Every selected source. */
  ids: string[];
  /** The source the preview and recipe follow: the one clicked last. */
  focus: string;
  /** Where a Shift+click range starts. */
  anchor: string;
}

/** Memoized: it re-renders for its own data, not for edits elsewhere. Live percentages update on their own. */
export const SourcesPanel = memo(function SourcesPanel({
  project,
  selection,
  onSelection,
  onCheck,
  onAdd,
  onRescan,
  onUnlink,
  onMoveToGroup,
  onRemove,
}: {
  project: Project;
  selection: SourceSelection;
  onSelection: (s: SourceSelection) => void;
  onCheck: (ids: string[], on: boolean) => void;
  onAdd: () => void;
  /** Read the opened folder again (F5). */
  onRescan: () => void;
  /** Move files into a new group with a copy of their recipe. */
  onUnlink: (ids: string[]) => void;
  onMoveToGroup: (ids: string[], group: string) => void;
  /** Take files out of the project (the files are not touched). */
  onRemove: (ids: string[]) => void;
}) {
  const { keys } = useShortcuts();
  const notify = useNotify();
  const { openMenu } = useMenu();
  const list = useRef<HTMLDivElement>(null);
  const drag = useRef<{ start: number; moved: boolean } | null>(null);
  const sources = project.sources;
  const ids = sources.map((s) => s.id);
  const selected = new Set(selection.ids);
  const checked = sources.filter((s) => s.ticked).length;
  // Group markers only appear once a second group exists (decision 18).
  const showGroups = project.groups.length > 1;
  const groupOf = (id: string): Group | undefined => project.groups.find((g) => g.id === id);

  const range = (a: string, b: string) => {
    const [i, j] = [ids.indexOf(a), ids.indexOf(b)].sort((x, y) => x - y);
    return ids.slice(i, j + 1);
  };

  // Click: select one. Ctrl+click: add or remove. Shift+click: a range from the anchor.
  const click = (id: string, e: React.MouseEvent | React.KeyboardEvent) => {
    if (e.shiftKey) onSelection({ ids: range(selection.anchor, id), focus: id, anchor: selection.anchor });
    else if (e.ctrlKey || e.metaKey) {
      const next = selected.has(id) ? selection.ids.filter((x) => x !== id) : [...selection.ids, id];
      onSelection({ ids: next.length ? next : [id], focus: id, anchor: id });
    } else onSelection({ ids: [id], focus: id, anchor: id });
  };

  // Click and drag down the list to select a run of files.
  useEffect(() => {
    const end = () => (drag.current = null);
    window.addEventListener("pointerup", end);
    return () => window.removeEventListener("pointerup", end);
  }, []);

  const onKeyDown = (e: React.KeyboardEvent) => {
    const i = ids.indexOf(selection.focus);
    if (!e.altKey && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
      e.preventDefault();
      const next = ids[Math.min(ids.length - 1, Math.max(0, i + (e.key === "ArrowDown" ? 1 : -1)))];
      if (e.shiftKey) onSelection({ ids: range(selection.anchor, next), focus: next, anchor: selection.anchor });
      else onSelection({ ids: [next], focus: next, anchor: next });
      list.current?.querySelector<HTMLElement>(`[data-id="${next}"]`)?.focus();
    } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a") {
      e.preventDefault();
      e.stopPropagation();
      onSelection({ ids, focus: selection.focus, anchor: ids[0] });
    }
  };

  const n = selection.ids.length;
  const what = n === 1 ? sources.find((s) => s.id === selection.ids[0])?.name ?? "1 file" : `${n} files`;
  const allChecked = sources.every((s) => !selected.has(s.id) || s.ticked);

  const menuItems = (): MenuItem[] => [
    { heading: what },
    {
      label: allChecked ? "Uncheck" : "Check",
      icon: allChecked ? <Square size={14} /> : <CheckSquare size={14} />,
      keys: keys.toggle_sources,
      onSelect: () => onCheck(selection.ids, !allChecked),
    },
    { label: "Select all", icon: <ListChecks size={14} />, keys: "Ctrl+A", onSelect: () => onSelection({ ids, focus: selection.focus, anchor: ids[0] }) },
    { separator: true },
    ...groupItems(selection.ids),
    { separator: true },
    { label: "Show in file manager", icon: <FolderOpen size={14} />, onSelect: () => showFile(sources.find((x) => x.id === selection.focus)) },
    { label: "Remove from project", icon: <Trash2 size={14} />, keys: keys.remove_selected, danger: true, onSelect: () => onRemove(selection.ids) },
  ];

  return (
    <aside className="pane left" aria-label="Sources">
      <div className="pane-head">
        <Eyebrow>SOURCES</Eyebrow>
        <span className="eyebrow num" title="Checked / total">
          {checked} / {sources.length}
        </span>
      </div>
      <div className="folder" title={project.folder}>
        <Folder size={13} />
        <span>{project.folder}</span>
      </div>
      <div className="src-list" role="listbox" aria-label="Source files" aria-multiselectable="true" ref={list} onKeyDown={onKeyDown}
        onMouseDown={(e) => {
          // A click on the empty space below the files clears the selection. The recipe and preview stay on
          // the file they were showing.
          if (e.button === 0 && !(e.target as HTMLElement).closest(".src-row") && selection.ids.length)
            onSelection({ ids: [], focus: selection.focus, anchor: selection.focus });
        }}
        onContextMenu={(e) => {
          // Rows have their own menu; this one is for the empty space around them.
          if ((e.target as HTMLElement).closest(".src-row")) return;
          openMenu(e, listMenu());
        }}
      >
        {sources.map((s, index) => {
          const group = groupOf(s.group);
          const trim = trimNotice(s.trim, s.frames, s.fps, keys.trim_clear);
          const style = showGroups && group ? ({ "--group": `var(--kind-${group.kind})` } as CSSProperties) : undefined;
          const isSel = selected.has(s.id);
          return (
            <div
              key={s.id}
              data-id={s.id}
              role="option"
              aria-selected={isSel}
              tabIndex={s.id === selection.focus ? 0 : -1}
              className={`src-row${isSel ? " sel" : ""}${s.id === selection.focus && n > 1 ? " focus" : ""}${s.ticked ? "" : " off"}${style ? " grouped" : ""}`}
              style={style}
              title={trim ? `${trim}\n${s.info}` : s.info}
              onPointerDown={(e) => {
                if (e.button !== 0) return;
                if (!e.shiftKey && !e.ctrlKey && !e.metaKey) drag.current = { start: index, moved: false };
              }}
              onPointerEnter={(e) => {
                if (!drag.current || !(e.buttons & 1)) return;
                drag.current.moved = true;
                const start = ids[drag.current.start];
                onSelection({ ids: range(start, s.id), focus: s.id, anchor: start });
              }}
              onClick={(e) => {
                if (drag.current?.moved) return;
                click(s.id, e);
              }}
              onContextMenu={(e) => {
                // Right-clicking outside the selection selects that row, as file managers do.
                if (!isSel) onSelection({ ids: [s.id], focus: s.id, anchor: s.id });
                openMenu(e, isSel ? menuItems() : menuFor(s));
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.ctrlKey && !e.metaKey && !e.altKey) {
                  e.preventDefault();
                  click(s.id, e);
                }
                if (isMenuKey(e)) openMenu(e, menuItems());
              }}
            >
              <Checkbox
                on={s.ticked}
                onChange={(on) => onCheck(isSel && n > 1 ? selection.ids : [s.id], on)}
                label={`Include ${s.name}`}
              />
              {trim && (
                <span className="src-trim" role="img" aria-label={trim} title={trim}>
                  <ZoomIn size={14} strokeWidth={2.5} />
                </span>
              )}
              <span className="src-name">{s.name}</span>
              {s.badges.map((b) => (
                <Tag key={b}>{b}</Tag>
              ))}
              {showGroups && group && (
                <Tag kind={`kind-${group.kind}`} title={`Group ${group.id}: ${group.recipe.name}`}>
                  {group.id}
                </Tag>
              )}
              {status(s)}
            </div>
          );
        })}
      </div>
      {n > 1 && <div className="sel-count">{n} selected · right-click for options</div>}
      <button className="add-btn" onClick={onAdd}>
        <Plus size={13} /> Add files or a folder
      </button>
      <div className="pane-tools">
        <button className="btn small" onClick={() => onUnlink(selection.ids)} disabled={!n} title={`Move ${what} into a new group, with a copy of the recipe`}>
          <Unlink size={13} /> Unlink
        </button>
        <button
          className="btn small"
          onClick={() => onMoveToGroup(selection.ids, project.groups[0].id)}
          disabled={!showGroups}
          title={showGroups ? `Link ${what} back to group ${project.groups[0].id}` : "Nothing is unlinked"}
        >
          <Link2 size={13} /> Link
        </button>
      </div>
    </aside>
  );

  function listMenu(): MenuItem[] {
    const folder = Boolean(project.path);
    return [
      { heading: project.folder || "Sources" },
      {
        label: folder ? "Refresh files" : "Refresh files (opened folders only)",
        icon: <RefreshCw size={14} />,
        keys: keys.rescan,
        disabled: !folder,
        onSelect: onRescan,
      },
      { label: "Add files or a folder", icon: <Plus size={14} />, onSelect: onAdd },
      ...(ids.length ? [{ label: "Select all", icon: <ListChecks size={14} />, keys: "Ctrl+A", onSelect: () => onSelection({ ids, focus: selection.focus, anchor: ids[0] }) }] : []),
    ];
  }

  function showFile(s: Source | undefined) {
    if (!s?.path) return;
    api
      .showFile(s.path)
      .then((r) => !r.opened && notify.push("info", "The file is in", r.path))
      .catch((e: Error) => notify.push("danger", "Could not open the folder", e.message));
  }

  /** Unlink, move to another group, link back: for the files a menu is about. */
  function groupItems(ids: string[]): MenuItem[] {
    const own = new Set(sources.filter((s) => ids.includes(s.id)).map((s) => s.group));
    const main = project.groups[0];
    return [
      { label: "Unlink into a new group", icon: <Unlink size={14} />, onSelect: () => onUnlink(ids) },
      ...project.groups
        .filter((g) => !(own.size === 1 && own.has(g.id)))
        .map((g) => ({ label: `Move to group ${g.id}`, icon: <Users size={14} />, onSelect: () => onMoveToGroup(ids, g.id) })),
      ...(showGroups && !(own.size === 1 && own.has(main.id))
        ? [{ label: `Link back to group ${main.id}`, icon: <Link2 size={14} />, onSelect: () => onMoveToGroup(ids, main.id) }]
        : []),
    ];
  }

  function menuFor(s: Source): MenuItem[] {
    return [
      { heading: s.name },
      { label: s.ticked ? "Uncheck" : "Check", icon: s.ticked ? <Square size={14} /> : <CheckSquare size={14} />, keys: keys.toggle_sources, onSelect: () => onCheck([s.id], !s.ticked) },
      { label: "Select all", icon: <ListChecks size={14} />, keys: "Ctrl+A", onSelect: () => onSelection({ ids, focus: s.id, anchor: ids[0] }) },
      { separator: true },
      ...groupItems([s.id]),
      { separator: true },
      { label: "Show in file manager", icon: <FolderOpen size={14} />, onSelect: () => showFile(s) },
      { label: "Remove from project", icon: <Trash2 size={14} />, keys: keys.remove_selected, danger: true, onSelect: () => onRemove([s.id]) },
    ];
  }
});
