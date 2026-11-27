import { useState } from "react";
import { ArrowDown, ArrowUp, ChevronDown, ChevronUp, CircleCheck, FolderOpen, Pause, RotateCcw, ScrollText, X } from "lucide-react";
import { isMenuKey, useMenu, type MenuItem } from "../lib/menu";
import { useNotify } from "../lib/notify";
import { useProgress } from "../lib/progress";
import type { Project, QueueItem } from "../lib/types";
import { Dot } from "./controls";

type Tab = "queue" | "log" | "report";

export function BottomPanel({
  project,
  collapsed,
  onCollapse,
  onResizeStart,
}: {
  project: Project;
  collapsed: boolean;
  onCollapse: (c: boolean) => void;
  onResizeStart: (e: React.PointerEvent) => void;
}) {
  const [tab, setTab] = useState<Tab>("queue");
  const { openMenu } = useMenu();
  const { notWired } = useNotify();

  const queueMenu = (q: Project["queue"][number]): MenuItem[] => {
    const later = (what: string) => () => notWired(what, "milestone 1");
    return [
      { heading: q.name },
      ...(q.state === "running"
        ? [{ label: "Pause", icon: <Pause size={14} />, onSelect: later("Pause a job") }]
        : q.state === "done"
          ? [{ label: "Open output folder", icon: <FolderOpen size={14} />, onSelect: later("Open output folder") }]
          : [
              { label: "Move up", icon: <ArrowUp size={14} />, onSelect: later("Reorder the queue") },
              { label: "Move down", icon: <ArrowDown size={14} />, onSelect: later("Reorder the queue") },
            ]),
      { label: "Show in log", icon: <ScrollText size={14} />, onSelect: () => setTab("log") },
      ...(q.state === "done" || q.state === "failed" ? [{ label: "Run again", icon: <RotateCcw size={14} />, onSelect: later("Run a job again") }] : []),
      { separator: true },
      { label: q.state === "done" ? "Remove from list" : "Cancel", icon: <X size={14} />, danger: true, onSelect: later("Cancel or remove a job") },
    ];
  };
  const done = project.queue.filter((q) => q.state === "done");

  const pick = (t: Tab) => {
    setTab(t);
    if (collapsed) onCollapse(false);
  };

  return (
    <div className={collapsed ? "bottom collapsed" : "bottom"}>
      {!collapsed && <div className="resize-h" onPointerDown={onResizeStart} role="separator" aria-label="Resize panel" />}
      <div className="tabs strip" role="tablist">
        {(
          [
            ["queue", "Queue", project.queue.length],
            ["log", "Log", null],
            ["report", "Report", null],
          ] as const
        ).map(([id, label, count]) => (
          <button key={id} role="tab" aria-selected={tab === id && !collapsed} className={tab === id && !collapsed ? "tab on" : "tab"} onClick={() => pick(id)}>
            {label}
            {count !== null && <em className="count">{count}</em>}
          </button>
        ))}
        <span className="grow" />
        <button className="icon-btn" aria-label={collapsed ? "Expand panel" : "Collapse panel"} title={collapsed ? "Expand" : "Collapse"} onClick={() => onCollapse(!collapsed)}>
          {collapsed ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
        </button>
      </div>

      {!collapsed && (
        <div className="bottom-body">
          {tab === "queue" &&
            project.queue.map((q) => (
              <div
                key={q.id}
                className="q-row"
                tabIndex={0}
                onContextMenu={(e) => openMenu(e, queueMenu(q))}
                onKeyDown={(e) => isMenuKey(e) && openMenu(e, queueMenu(q))}
              >
                <div className="q-name">
                  <span className="q-title">
                    <Dot kind={`kind-${q.kind}`} />
                    {q.name}
                  </span>
                  <small>{q.state === "running" ? q.detail : `${q.route} · ${q.detail}`}</small>
                </div>
                <QueueProgress q={q} />
              </div>
            ))}
          {tab === "log" && (
            <div className="log">
              {project.log.map((l, i) => (
                <div key={i} className={`log-line log-${l.level}`}>
                  <span className="log-time num">{l.time}</span>
                  <span>{l.text}</span>
                </div>
              ))}
            </div>
          )}
          {tab === "report" &&
            (done.length === 0 ? (
              <p className="muted">No finished jobs yet.</p>
            ) : (
              done.map((q) => (
                <div key={q.id} className="report">
                  <CircleCheck size={15} className="ok-text" />
                  <div>
                    <div className="q-title">{q.name}</div>
                    <small className="muted">
                      {q.route} · {q.detail} · output verified · HDR none · 2 audio, 1 subtitle, 5 chapters kept
                    </small>
                  </div>
                </div>
              ))
            ))}
        </div>
      )}
    </div>
  );
}

/** Live meter and percentage: its own component, so a progress tick re-renders only this. */
function QueueProgress({ q }: { q: QueueItem }) {
  const progress = useProgress().jobs[q.id] ?? q.progress;
  return (
    <>
      <div className="meter">
        <i className={q.state === "done" ? "done" : ""} style={{ width: `${progress}%` }} />
      </div>
      <div className="q-state num">
        {q.state === "done" ? "Done" : q.state === "running" ? `${progress.toFixed(0)}%` : "Queued"}
      </div>
    </>
  );
}
