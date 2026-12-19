import { useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { ArrowDown, ArrowDownToLine, ArrowUp, ArrowUpToLine, Box, ChevronDown, ChevronUp, CircleAlert, CircleCheck, Cpu, FileCode, FolderOpen, GripVertical, Pause, Play, RotateCcw, ScrollText, X } from "lucide-react";
import { api } from "../lib/api";
import { clock } from "../lib/engines";
import { isMenuKey, useMenu, type MenuItem } from "../lib/menu";
import { useNotify } from "../lib/notify";
import { dropIndex, queueOrder } from "../lib/queue";
import { diagnosis } from "../lib/performance";
import { PerformanceReport } from "./PerformanceReport";
import { useProgress } from "../lib/progress";
import type { JobDetails, Project, QueueItem } from "../lib/types";
import { Dot, Eyebrow } from "./controls";

type Tab = "queue" | "log" | "report";

type JobAction = "cancel" | "remove" | "clear" | "show" | "rerun" | "pause" | "resume";

export function BottomPanel({
  project,
  collapsed,
  onCollapse,
  onResizeStart,
  onJob,
  showCommands,
  paused,
}: {
  project: Project;
  collapsed: boolean;
  onCollapse: (c: boolean) => void;
  onResizeStart: (e: React.PointerEvent) => void;
  onJob: (action: JobAction, job?: QueueItem) => void;
  /** Settings > Advanced: open the report on a job's script and commands. */
  showCommands: boolean;
  /** The queue is paused: the running job finishes, the rest wait. */
  paused: boolean;
}) {
  const [tab, setTab] = useState<Tab>("queue");
  const [reportOn, setReportOn] = useState<string | null>(null);
  const { openMenu } = useMenu();
  const logEnd = useRef<HTMLDivElement>(null);
  const notify = useNotify();
  const { waiting, positions } = useMemo(() => queueOrder(project.queue), [project.queue]);
  const [drag, setDrag] = useState("");
  const [over, setOver] = useState<number | null>(null);
  const from = positions.get(drag);

  // A worker can take the dragged job or its neighbor while the pointer is down.
  useEffect(() => {
    setOver(null);
    if (drag && !positions.has(drag)) setDrag("");
  }, [positions, drag]);

  const move = (id: string, index: number) => {
    const pos = positions.get(id);
    if (!pos || index === pos.index || index < pos.first || index > pos.last) return;
    // Send stable IDs. The event connection supplies the resulting queue, including any newer changes.
    api.moveJob(id, waiting[index].id, index > pos.index)
      .catch((err: Error) => notify.push("warn", "Could not move the job", err.message));
  };

  const moveItems = (id: string): MenuItem[] => {
    const pos = positions.get(id);
    if (!pos || waiting.length < 2) return [];
    const { first, last, index } = pos;
    return [
      { separator: true },
      { label: first ? "Move just after required builds" : "Move to top", icon: <ArrowUpToLine size={14} />,
        disabled: index === first, onSelect: () => move(id, first) },
      { label: "Move up", icon: <ArrowUp size={14} />, disabled: index === first, onSelect: () => move(id, index - 1) },
      { label: "Move down", icon: <ArrowDown size={14} />, disabled: index === last, onSelect: () => move(id, index + 1) },
      { label: last < waiting.length - 1 ? "Move just before first use" : "Move to bottom", icon: <ArrowDownToLine size={14} />,
        disabled: index === last, onSelect: () => move(id, last) },
    ];
  };

  const target = (e: DragEvent, id: string) => {
    const pos = positions.get(id);
    if (!from || !pos) return null;
    const box = e.currentTarget.getBoundingClientRect();
    return dropIndex(from, pos, e.clientY >= box.top + box.height / 2);
  };
  const clearDrag = () => { setDrag(""); setOver(null); };

  const report = (q: QueueItem) => {
    setReportOn(q.id);
    pick("report");
  };

  const queueMenu = (q: QueueItem): MenuItem[] => {
    const active = q.state === "running" || q.state === "queued";
    return [
      { heading: q.name },
      ...(q.state === "done" && q.output ? [{ label: "Open output folder", icon: <FolderOpen size={14} />, onSelect: () => onJob("show", q) }] : []),
      { label: "Report, script and commands", icon: <FileCode size={14} />, onSelect: () => report(q) },
      { label: "Show in log", icon: <ScrollText size={14} />, onSelect: () => pick("log") },
      ...moveItems(q.id),
      ...(active
        ? [
            paused
              ? { label: "Resume the queue", icon: <Play size={14} />, onSelect: () => onJob("resume") }
              : { label: "Pause the queue after this job", icon: <Pause size={14} />, onSelect: () => onJob("pause") },
          ]
        : []),
      ...((q.state === "failed" || q.state === "cancelled" || q.state === "done") && !q.engine && !q.convert
        ? [{ label: "Run again", icon: <RotateCcw size={14} />, onSelect: () => onJob("rerun", q) }]
        : []),
      { separator: true },
      active
        ? { label: "Cancel", icon: <X size={14} />, danger: true, onSelect: () => onJob("cancel", q) }
        : { label: "Remove from list", icon: <X size={14} />, onSelect: () => onJob("remove", q) },
    ];
  };

  const pick = (t: Tab) => {
    setTab(t);
    if (collapsed) onCollapse(false);
  };

  // Keep the newest log line in view.
  useEffect(() => {
    if (tab === "log") logEnd.current?.scrollIntoView({ block: "end" });
  }, [tab, project.log.length]);

  const finished = project.queue.some((q) => !["queued", "running"].includes(q.state));
  const shownReport = project.queue.find((q) => q.id === reportOn)
    ?? project.queue.find((q) => q.state === "running")
    ?? [...project.queue].reverse().find((q) => q.state !== "queued");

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
        {paused && (
          <button className="btn small" onClick={() => onJob("resume")} title="The running job finishes; the rest wait until you resume">
            <Play size={13} /> Paused · Resume
          </button>
        )}
        {tab === "queue" && finished && !collapsed && (
          <button className="btn small" onClick={() => onJob("clear")}>
            Clear finished
          </button>
        )}
        <button className="icon-btn" aria-label={collapsed ? "Expand panel" : "Collapse panel"} title={collapsed ? "Expand" : "Collapse"} onClick={() => onCollapse(!collapsed)}>
          {collapsed ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
        </button>
      </div>

      {!collapsed && (
        <div className="bottom-body">
          {tab === "queue" && project.queue.length === 0 && <p className="muted pad">The queue is empty. Check the boxes next to the files you want to process, then press Start.</p>}
          {tab === "queue" &&
            project.queue.map((q) => {
              const pos = positions.get(q.id);
              const movable = !!pos && pos.first < pos.last;
              const mark = from && pos && over === pos.index ? (over < from.index ? " q-before" : " q-after") : "";
              return (
                <div
                  key={q.id}
                  className={`q-row${drag === q.id ? " q-dragging" : ""}${mark}`}
                  tabIndex={0}
                  draggable={movable}
                  onDragStart={(e) => {
                    if (!movable) return e.preventDefault();
                    e.dataTransfer.effectAllowed = "move";
                    e.dataTransfer.setData("application/x-amberkit-job", q.id);
                    setDrag(q.id);
                  }}
                  onDragEnd={clearDrag}
                  onDragOver={(e) => {
                    if (!drag) return;
                    const next = target(e, q.id);
                    if (next !== null) {
                      e.preventDefault();
                      e.dataTransfer.dropEffect = "move";
                    }
                    setOver(next);
                  }}
                  onDragLeave={(e) => {
                    if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(null);
                  }}
                  onDrop={(e) => {
                    if (!drag) return;
                    e.preventDefault();
                    const next = target(e, q.id);
                    if (next !== null) move(drag, next);
                    clearDrag();
                  }}
                  onDoubleClick={() => report(q)}
                  onContextMenu={(e) => openMenu(e, queueMenu(q))}
                  onKeyDown={(e) => isMenuKey(e) && openMenu(e, queueMenu(q))}
                >
                  {movable && <span className="q-grip" title="Drag to reorder or right-click for move options"><GripVertical size={14} /></span>}
                  <div className="q-name">
                    <span className="q-title" title={q.name}>
                      {q.engine ? <Cpu size={12} className="accent-text" /> : q.convert ? <Box size={12} className="accent-text" /> : <Dot kind={`kind-${q.kind}`} />}
                      {q.name}
                    </span>
                    <QueueDetail q={q} />
                  </div>
                  <QueueProgress q={q} />
                </div>
              );
            })}
          {tab === "log" && (
            <div className="log">
              {project.log.length === 0 && <p className="muted">Nothing has happened yet.</p>}
              {project.log.map((l, i) => (
                <div key={i} className={`log-line log-${l.level}`}>
                  <span className="log-time num">{l.time}</span>
                  <span>{l.text}</span>
                </div>
              ))}
              <div ref={logEnd} />
            </div>
          )}
          {tab === "report" && (shownReport ? <JobReport key={shownReport.id} q={shownReport} onJob={onJob} showCommands={showCommands || reportOn === shownReport.id} /> : <p className="muted pad">No jobs yet.</p>)}
        </div>
      )}
    </div>
  );
}

/** One job: what happened, where the output went, and (rule 2) the exact script and commands. */
function JobReport({ q, onJob, showCommands }: { q: QueueItem; onJob: (action: JobAction, job?: QueueItem) => void; showCommands: boolean }) {
  const [details, setDetails] = useState<JobDetails | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(showCommands);

  useEffect(() => {
    api.jobDetails(q.id).then(setDetails).catch((e: Error) => setError(e.message));
  }, [q.id, q.state]);

  const icon =
    q.state === "done" ? <CircleCheck size={15} className="ok-text" /> : q.state === "failed" ? <CircleAlert size={15} className="danger-text" /> : <Cpu size={15} className="muted" />;
  return (
    <div className="job-report">
      <div className="report">
        {icon}
        <div className="grow">
          <div className="q-title">{q.name}</div>
          <small className="muted">
            <ReportDetail q={q} />
          </small>
          {q.output && <small className="muted block">Saved as {q.output}</small>}
        </div>
        {q.output && (
          <button className="btn small" onClick={() => onJob("show", q)}>
            <FolderOpen size={13} /> Open folder
          </button>
        )}
        <button className="btn small" onClick={() => setOpen((o) => !o)}>
          <FileCode size={13} /> {open ? "Hide" : "Show"} script and commands
        </button>
      </div>
      <PerformanceReport job={q} saved={details?.performance} />
      {error && <p className="danger-text small">{error}</p>}
      {details && details.log.length > 0 && (
        <pre className="report-log">{details.log.slice(-12).join("\n")}</pre>
      )}
      {open && details && (q.engine || q.convert) && (
        <p className="muted small">
          {q.engine ? "Engine builds" : "Conversions"} run inside Amberkit; there is no script or command to show. The log above says what was done.
        </p>
      )}
      {open && details && !q.engine && !q.convert && (
        <>
          {details.script ? (
            <>
              <Eyebrow small>VAPOURSYNTH SCRIPT</Eyebrow>
              <pre className="code-block">{details.script}</pre>
            </>
          ) : (
            <p className="muted small">This job runs no VapourSynth script: FFmpeg does all of it.</p>
          )}
          {details.commands && (
            <>
              <Eyebrow small>COMMANDS</Eyebrow>
              <pre className="code-block">{details.commands}</pre>
            </>
          )}
          {!details.script && !details.commands && <p className="muted small">The script and commands are written when the job starts.</p>}
        </>
      )}
    </div>
  );
}

function ReportDetail({ q }: { q: QueueItem }) {
  const live = useProgress().jobs[q.id];
  return <>{q.route} · {q.state === "running" && live ? live.detail : q.detail}</>;
}

function QueueDetail({ q }: { q: QueueItem }) {
  const live = useProgress().jobs[q.id];
  let detail = q.state === "running" && live ? live.detail : q.detail;
  // Engine builds report their phase often, which also keeps this time current.
  if (q.state === "running" && q.engine && q.started) detail += ` · ${clock(Date.now() / 1000 - q.started)}`;
  const [label, hint] = diagnosis(live?.performance);
  if (q.state === "running" && label) {
    return <small className="q-live" title={`${detail} · ${hint} Double-click for the report.`}>{detail} · <span className="accent-text">{label}</span></small>;
  }
  return <small>{q.state === "running" ? detail : `${q.route} · ${detail}`}</small>;
}

/** Live meter and percentage: its own component, so a progress tick re-renders only this. */
function QueueProgress({ q }: { q: QueueItem }) {
  const live = useProgress().jobs[q.id];
  const progress = q.state === "running" && live ? live.progress : q.progress;
  return (
    <>
      <div className="meter">
        <i className={q.state === "done" ? "done" : q.state === "failed" ? "failed" : ""} style={{ width: `${progress}%` }} />
      </div>
      <div className="q-state num">
        {q.state === "done"
          ? "Done"
          : q.state === "running"
            ? `${progress.toFixed(0)}%`
            : q.state === "failed"
              ? "Failed"
              : q.state === "cancelled"
                ? "Canceled"
                : "Queued"}
      </div>
    </>
  );
}
