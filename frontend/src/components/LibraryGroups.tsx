import { useEffect, useRef, useState, type DragEvent, type ReactNode } from "react";
import { ArrowDown, ArrowUp, ChevronDown, ChevronRight, Ellipsis, FolderInput, FolderMinus, FolderPlus, GripVertical, Pencil } from "lucide-react";
import { api } from "../lib/api";
import { dropChange, type Drag, type GroupChange, type LibraryGroup, type LibraryTab, type Target } from "../lib/libraryGroups";
import { isMenuKey, useMenu, type MenuItem } from "../lib/menu";
import { useNotify } from "../lib/notify";
import { Dialog } from "./Dialog";
import { NameDialog } from "./NameDialog";
import { Tag } from "./controls";

export interface Entry {
  id: string;
  name: string;
  tag: string;
  description: string;
  builtin: boolean;
}

type Naming = { rename?: LibraryGroup; item?: Entry };

export function LibraryGroups({ tab, view, items, icon, menu, open, rename, children }: {
  tab: LibraryTab;
  view: "grid" | "list";
  items: Entry[];
  icon: ReactNode;
  menu: (entry: Entry) => MenuItem[];
  open: (entry: Entry) => void;
  rename: (entry: Entry) => void;
  children: ReactNode;
}) {
  const { openMenu } = useMenu();
  const notify = useNotify();
  const [groups, setGroups] = useState<LibraryGroup[]>([]);
  const [problem, setProblem] = useState("");
  const [naming, setNaming] = useState<Naming | null>(null);
  const [moving, setMoving] = useState<Entry | null>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [over, setOver] = useState<Target | null>(null);
  const pending = useRef(Promise.resolve());
  const byId = new Map(items.map((item) => [item.id, item]));
  // Changes in model progress or a description don't affect the layout.
  const ids = JSON.stringify([...byId.keys()]);
  useEffect(() => {
    let current = true;
    pending.current = pending.current.then(async () => {
      if (!current) return;
      try {
        const layout = await api.libraryGroups(tab);
        if (current) {
          setGroups(layout);
          setProblem("");
        }
      } catch (err) {
        if (current) setProblem((err as Error).message);
      }
    });
    return () => { current = false; };
  }, [ids, tab]);

  const change = (edit: GroupChange) => {
    pending.current = pending.current.then(async () => {
      try {
        setGroups(await api.changeLibraryGroups(tab, edit));
        setNaming(null);
        setMoving(null);
        if (edit.action === "remove") notify.push("ok", "Group removed", "Its items are now in Ungrouped.");
      } catch (err) {
        notify.push("danger", "Could not change Library groups", (err as Error).message);
      }
    });
  };

  const groupMenu = (g: LibraryGroup, index: number): MenuItem[] => [
    { heading: g.name },
    { label: "Move group up", icon: <ArrowUp size={14} />, disabled: index <= 1,
      onSelect: () => change({ action: "reorder", group: g.id, anchor: groups[index - 1].id, after: false }) },
    { label: "Move group down", icon: <ArrowDown size={14} />, disabled: index === groups.length - 1,
      onSelect: () => change({ action: "reorder", group: g.id, anchor: groups[index + 1].id, after: true }) },
    ...(g.id === "builtin" ? [] : [
      { label: "Rename group…", icon: <Pencil size={14} />, keys: "F2", onSelect: () => setNaming({ rename: g }) },
      { label: "Remove group and keep items", icon: <FolderMinus size={14} />, onSelect: () => change({ action: "remove", group: g.id }) },
    ]),
  ];

  const clearDrag = () => { setDrag(null); setOver(null); };
  const begin = (e: DragEvent, source: Drag) => {
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", source.id);
    setDrag(source);
  };
  const target = (e: DragEvent, group: string, item?: string): Target => {
    const rect = e.currentTarget.getBoundingClientRect();
    const after = item && view === "grid" ? e.clientX > rect.left + rect.width / 2 : e.clientY > rect.top + rect.height / 2;
    return { group, item, after };
  };
  const zone = (group: string, item?: string) => ({
    onDragOver: (e: DragEvent) => {
      const next = target(e, group, item);
      if (!drag || !dropChange(drag, next)) return;
      e.preventDefault();
      if (over?.group !== group || over?.item !== item || over?.after !== next.after) setOver(next);
    },
    onDragLeave: (e: DragEvent) => {
      if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(null);
    },
    onDrop: (e: DragEvent) => {
      if (!drag) return;
      e.preventDefault();
      const edit = dropChange(drag, target(e, group, item));
      if (edit) change(edit);
      clearDrag();
    },
  });
  const mark = (group: string, item?: string) => {
    if (!over || over.group !== group || over.item !== item) return "";
    if (!item && drag?.kind === "item") return " lib-receive";
    return over.after ? " lib-after" : " lib-before";
  };

  const renderItem = (entry: Entry, group: string) => {
    const actions = (): MenuItem[] => [
      { heading: entry.name },
      { label: "Move to group…", icon: <FolderInput size={14} />, disabled: !!problem, onSelect: () => setMoving(entry) },
      ...menu(entry),
    ];
    return (
      <div key={entry.id} className={`lib-item${mark(group, entry.id)}`} tabIndex={0}
        draggable={!problem} onDragStart={(e) => begin(e, { kind: "item", id: entry.id })} onDragEnd={clearDrag}
        {...zone(group, entry.id)} title={view === "grid" ? entry.description : undefined}
        onDoubleClick={() => open(entry)} onContextMenu={(e) => openMenu(e, actions())}
        onKeyDown={(e) => {
          if (!e.ctrlKey && !e.metaKey && !e.altKey && (e.key === "Enter" || e.key === "F2")) {
            e.preventDefault();
            if (e.key === "Enter") open(entry);
            else rename(entry);
          }
          if (isMenuKey(e)) openMenu(e, actions());
        }}
      >
        <span className="lib-icon">{icon}</span>
        <span className="lib-name" title={entry.name}>{entry.name}</span>
        <span className="lib-desc">{entry.description}</span>
        <Tag>{entry.tag}</Tag>
      </div>
    );
  };

  return (
    <>
      <div className="lib-tools">
        <button className="btn small" onClick={() => setNaming({})} disabled={!!problem || !groups.length}>
          <FolderPlus size={14} /> New group
        </button>
        {children}
      </div>
      {problem ? (
        <>
          <div className="msg msg-warn">{problem}</div>
          <div className={view === "grid" ? "lib-grid" : "lib-rows"}>{items.map((entry) => renderItem(entry, ""))}</div>
        </>
      ) : groups.map((g, index) => {
        const loose = g.id === "ungrouped";
        const members = g.items.flatMap((id) => byId.get(id) ?? []);
        if (loose && !members.length && groups.length === 2 && groups[1].id === "builtin") return null;
        return (
          <section className="lib-group" key={g.id}>
            <div className={`lib-group-head${mark(g.id)}`} {...zone(g.id)}
              draggable={!loose} onDragStart={(e) => begin(e, { kind: "group", id: g.id })} onDragEnd={clearDrag}
              onContextMenu={(e) => !loose && openMenu(e, groupMenu(g, index))}
            >
              {!loose && <GripVertical size={14} className="lib-grip" />}
              <button className="lib-toggle" aria-expanded={!g.collapsed}
                onClick={() => change({ action: "collapse", group: g.id, collapsed: !g.collapsed })}
                onKeyDown={(e) => {
                  if (!loose && isMenuKey(e)) openMenu(e, groupMenu(g, index));
                  if (!loose && g.id !== "builtin" && e.key === "F2") {
                    e.preventDefault();
                    setNaming({ rename: g });
                  }
                }}
              >
                {g.collapsed ? <ChevronRight size={15} /> : <ChevronDown size={15} />}
                <span>{g.name}</span><em className="count">{members.length}</em>
              </button>
              {!loose && <button className="icon-btn" aria-label={`Options for ${g.name}`} onClick={(e) => openMenu(e, groupMenu(g, index))}>
                <Ellipsis size={16} />
              </button>}
            </div>
            {!g.collapsed && (members.length ? (
              <div className={view === "grid" ? "lib-grid" : "lib-rows"}>
                {members.map((entry) => renderItem(entry, g.id))}
              </div>
            ) : (
              <div className={`lib-empty${mark(g.id)}`} {...zone(g.id)}>Drop {tab === "filters" ? "VS filters" : tab} here</div>
            ))}
          </section>
        );
      })}
      {moving && (
        <Dialog title="Move to group" onClose={() => setMoving(null)}
          actions={<>
            <button className="btn" onClick={() => { setNaming({ item: moving }); setMoving(null); }}><FolderPlus size={14} /> New group…</button>
            <span className="grow" /><button className="btn" onClick={() => setMoving(null)}>Cancel</button>
          </>}
        >
          <p>{moving.name}</p>
          <div className="lib-destinations">
            {groups.map((g) => (
              <button key={g.id} className="btn ghost" disabled={g.items.includes(moving.id)}
                onClick={() => change({ action: "move", item: moving.id, group: g.id })}>
                <span className="grow">{g.name}</span><em className="count">{g.items.length}</em>
              </button>
            ))}
          </div>
        </Dialog>
      )}
      {naming && <NameDialog title={naming.rename ? "Rename group" : "New group"} label="Group name"
        initial={naming.rename?.name} confirm={naming.rename ? "Rename" : naming.item ? "Create and move" : "Create"}
        note={naming.item ? `Move “${naming.item.name}” into the new group.` : undefined}
        onClose={() => setNaming(null)}
        onSubmit={(name) => change(naming.rename ? { action: "rename", group: naming.rename.id, name } :
          { action: "create", name, item: naming.item?.id })}
      />}
    </>
  );
}
