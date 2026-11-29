import { useEffect, useState } from "react";
import { CircleAlert, Copy, SquareTerminal, TriangleAlert } from "lucide-react";
import type { CommandPreview } from "../lib/types";
import { Dialog } from "./Dialog";
import { Eyebrow } from "./controls";

/** The exact FFmpeg command (and VapourSynth script) a job would run for one file (rule 2). */
export function CommandDialog({ load, onClose }: { load: () => Promise<CommandPreview>; onClose: () => void }) {
  const [preview, setPreview] = useState<CommandPreview | null>(null);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState("");

  useEffect(() => {
    load()
      .then(setPreview)
      .catch((e: Error) => setError(e.message));
  }, [load]);

  const copy = (what: string, text: string) =>
    navigator.clipboard
      ?.writeText(text)
      .then(() => setCopied(what))
      .catch(() => undefined);

  return (
    <Dialog
      title={preview ? `Command for ${preview.file}` : "Command"}
      icon={<SquareTerminal size={17} className="accent-text" />}
      wide
      onClose={onClose}
      actions={
        <>
          {preview && (
            <button className="btn" onClick={() => copy("commands", preview.commands)}>
              <Copy size={13} /> {copied === "commands" ? "Copied" : "Copy the command"}
            </button>
          )}
          <button className="btn primary" onClick={onClose}>
            Close
          </button>
        </>
      }
    >
      {error && (
        <div className="msg msg-danger">
          <CircleAlert size={14} />
          <span>{error}</span>
        </div>
      )}
      {!preview && !error && <p className="muted">Working it out…</p>}
      {preview && (
        <>
          <p className="muted">
            Route: <strong>{preview.route}</strong>. Output: <code>{preview.output}</code>. This is what a job for this file would run now, with the
            recipe as it is; nothing is started.
          </p>
          {preview.problems.map((p, i) => (
            <div key={i} className={p.level === "error" ? "msg msg-danger" : "msg msg-warn"}>
              {p.level === "error" ? <CircleAlert size={14} /> : <TriangleAlert size={14} />}
              <span>{p.message}</span>
            </div>
          ))}
          <Eyebrow small>FFMPEG</Eyebrow>
          <pre className="code-block command-block">{preview.commands}</pre>
          {preview.script && (
            <>
              <Eyebrow small>VAPOURSYNTH SCRIPT (job.vpy)</Eyebrow>
              <pre className="code-block command-block">{preview.script}</pre>
            </>
          )}
        </>
      )}
    </Dialog>
  );
}
