import { FolderOpen, Play, Settings } from "lucide-react";
import { Logo } from "./controls";

export type Section = "work" | "library";

const SECTIONS: { id: Section; label: string }[] = [
  { id: "work", label: "Work" },
  { id: "library", label: "Library" },
];

export function TopBar({
  section,
  onSection,
  onOpenFolder,
  onSettings,
  onStart,
  jobs,
}: {
  section: Section;
  onSection: (s: Section) => void;
  onOpenFolder: () => void;
  onSettings: () => void;
  onStart: () => void;
  jobs: number;
}) {
  return (
    <header className="topbar">
      <Logo />
      <nav className="tabs nav" aria-label="Sections">
        {SECTIONS.map((s) => (
          <button
            key={s.id}
            className={section === s.id ? "tab on" : "tab"}
            aria-current={section === s.id ? "page" : undefined}
            onClick={() => onSection(s.id)}
            title={`${s.label} (${s.id === "work" ? "1" : "2"})`}
          >
            {s.label}
          </button>
        ))}
      </nav>
      <div className="grow" />
      <button className="btn ghost" onClick={onOpenFolder} title="Open folder (Ctrl+O)">
        <FolderOpen size={15} />
        Open folder
      </button>
      <button className="btn ghost icon-only" onClick={onSettings} title="Settings (Ctrl+,)" aria-label="Settings">
        <Settings size={16} />
      </button>
      <button className="btn primary" onClick={onStart} title="Start queue (Ctrl+Enter)" disabled={jobs === 0}>
        <Play size={14} fill="currentColor" />
        {jobs === 0 ? "Nothing to start" : `Start ${jobs} job${jobs === 1 ? "" : "s"}`}
      </button>
    </header>
  );
}
