import { useRef, useState } from "react";
import { CircleAlert, Link2 } from "lucide-react";
import type { Source } from "../lib/types";
import { Dialog } from "./Dialog";

const stem = (name: string) => name.replace(/\.[^.]+$/, "");

/** A title made safe as a file name on Windows and Linux. */
export const cleanName = (text: string) =>
  text
    .replace(/[<>:"/\\|?*\u0000-\u001f]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/\.+$/, "");

export type NameChange = { outName?: string; outTitle?: string };

/**
 * Edit the names (and titles) of several episodes at once, one per line, like a file manager's batch rename:
 * type, paste a list, or edit many lines together. Line 1 is the first file shown, and so on.
 */
export function BatchNames({
  files,
  linked,
  ext,
  onApply,
  onClose,
}: {
  files: Source[];
  /** Names and titles linked: one list sets both. */
  linked: boolean;
  ext: string;
  onApply: (changes: Record<string, NameChange>) => void;
  onClose: () => void;
}) {
  const [names, setNames] = useState(() => files.map((f) => (linked ? f.outTitle || f.outName || f.title || stem(f.name) : f.outName || stem(f.name))).join("\n"));
  const [titles, setTitles] = useState(() => files.map((f) => f.outTitle || f.title || "").join("\n"));
  const lists = useRef<HTMLDivElement>(null);
  // One line per file. Empty lines are allowed (an empty title keeps the source's); only extra empty lines
  // at the end, past the last file, are dropped.
  const lines = (text: string) => {
    const out = text.split("\n");
    while (out.length > files.length && out[out.length - 1].trim() === "") out.pop();
    return out;
  };
  const wrong = lines(names).length !== files.length || (!linked && lines(titles).length !== files.length);

  // The file list and both boxes scroll together, so each line stays beside its file.
  const sync = (e: React.UIEvent<HTMLElement>) => {
    const top = e.currentTarget.scrollTop;
    lists.current?.querySelectorAll<HTMLElement>(".batch-col").forEach((el) => {
      if (el !== e.currentTarget) el.scrollTop = top;
    });
  };

  const apply = () => {
    const n = lines(names);
    const t = lines(titles);
    const changes: Record<string, NameChange> = {};
    files.forEach((f, i) => {
      const line = n[i].trim();
      if (linked) {
        // The title as typed; the file name the same, without characters file names cannot have.
        changes[f.id] = { outTitle: line && line !== f.title ? line : undefined, outName: line && cleanName(line) !== stem(f.name) ? cleanName(line) : undefined };
      } else {
        const title = t[i].trim();
        changes[f.id] = { outName: line && cleanName(line) !== stem(f.name) ? cleanName(line) : undefined, outTitle: title && title !== f.title ? title : undefined };
      }
    });
    onApply(changes);
  };

  return (
    <Dialog
      title={`Edit ${files.length} name${files.length === 1 ? "" : "s"}`}
      wide
      onClose={onClose}
      actions={
        <>
          <button className="btn" onClick={onClose}>
            Cancel
          </button>
          <button className="btn primary" disabled={wrong} onClick={apply}>
            Apply
          </button>
        </>
      }
    >
      <p className="muted">
        One line per file, in the order shown. Type, paste a list, or select several lines and edit them together. A line left as the source's
        name or title keeps it.{linked && " Names and titles are linked: each line sets both (characters a file name cannot have are left out of the name)."}
      </p>
      <div className={linked ? "batch-names linked" : "batch-names"} ref={lists}>
        <div className="batch-head">File</div>
        <div className="batch-head">{linked ? <><Link2 size={12} /> Name and title</> : `Output name (.${ext})`}</div>
        {!linked && <div className="batch-head">Title</div>}
        <pre className="batch-col batch-files" onScroll={sync}>
          {files.map((f) => f.name).join("\n")}
        </pre>
        <textarea className="batch-col input" value={names} onChange={(e) => setNames(e.target.value)} onScroll={sync} spellCheck={false} wrap="off" autoFocus aria-label="Output names, one per line" />
        {!linked && <textarea className="batch-col input" value={titles} onChange={(e) => setTitles(e.target.value)} onScroll={sync} spellCheck={false} wrap="off" aria-label="Titles, one per line" />}
      </div>
      {wrong && (
        <div className="msg msg-warn">
          <CircleAlert size={14} />
          <span>
            Each list needs exactly {files.length} line{files.length === 1 ? "" : "s"}, one for each file.
          </span>
        </div>
      )}
    </Dialog>
  );
}
