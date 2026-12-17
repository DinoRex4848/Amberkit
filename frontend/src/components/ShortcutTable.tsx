import { useRef, useState } from "react";
import { ArrowRight, Download, RotateCcw, Upload, X } from "lucide-react";
import { api } from "../lib/api";
import { useNotify } from "../lib/notify";
import { eventKeys, useShortcuts } from "../lib/shortcuts";
import type { Shortcut } from "../lib/types";
import { Eyebrow, Kbd } from "./controls";
import { Dialog } from "./Dialog";

type Changes = Record<string, string>;

interface Review {
  title: string;
  message: string;
  action: string;
  changes: Changes;
}

interface Props {
  shortcuts: Shortcut[];
  wired: Set<string>;
  onShortcuts: (changes: Changes) => Promise<unknown>;
  filtered?: boolean;
}

function KeyCaps({ keys }: { keys: string }) {
  return keys ? <Kbd keys={keys} /> : <span className="muted">Unassigned</span>;
}

export function ShortcutTable({ shortcuts, wired, onShortcuts, filtered }: Props) {
  const { actions, keys } = useShortcuts();
  const notify = useNotify();
  const file = useRef<HTMLInputElement>(null);
  const [recording, setRecording] = useState("");
  const [review, setReview] = useState<Review | null>(null);
  const [busy, setBusy] = useState(false);
  const [fileMessage, setFileMessage] = useState<{ kind: "ok" | "info" | "danger"; text: string } | null>(null);
  const groups = [...new Set(shortcuts.map((s) => s.group))];
  const defaults = Object.fromEntries(shortcuts.map((s) => [`keyboard.${s.id}`, s.keys]));
  const differences = (changes: Changes) => actions.filter((s) => {
    const next = changes[`keyboard.${s.id}`];
    return next !== undefined && next !== s.keys;
  });

  async function save(changes: Changes) {
    setReview(null);
    setFileMessage(null);
    setBusy(true);
    try {
      await onShortcuts(changes);
    } finally {
      setBusy(false);
    }
  }

  function assign(s: Shortcut, next: string) {
    setRecording("");
    if (keys[s.id] === next) return;
    const changes = { [`keyboard.${s.id}`]: next };
    // Search results may hide the other action.
    const other = next && actions.find((a) => a.keys === next);
    if (other) {
      setReview({
        title: "Shortcut in use",
        message: `Reassigning ${next} to “${s.label}” will leave “${other.label}” without a shortcut.`,
        action: "Reassign",
        changes: { ...changes, [`keyboard.${other.id}`]: "" },
      });
    } else void save(changes);
  }

  function capture(e: React.KeyboardEvent, s: Shortcut) {
    if (recording !== s.id) return;
    e.stopPropagation();
    if (e.key === "Tab") return; // Moving focus cancels recording.
    e.preventDefault();
    if (e.repeat || e.nativeEvent.isComposing) return;
    if (e.key === "Escape") return setRecording("");
    if (["Control", "Alt", "Shift", "Meta", "AltGraph"].includes(e.key)) return;
    const next = eventKeys(e.nativeEvent);
    if (!next || next === "Alt+F4" || next === "Shift+F10") {
      notify.push("warn", "That key is unavailable", "Try another key or press Esc to cancel.");
      return;
    }
    assign(s, next);
  }

  async function importFile(input: File) {
    setBusy(true);
    setFileMessage(null);
    try {
      if (input.size > 65536) throw new Error("Choose a shortcuts file of 64 KB or less.");
      const text = new TextDecoder("utf-8", { fatal: true }).decode(await input.arrayBuffer());
      const { changes } = await api.previewShortcuts(text);
      if (!differences(changes).length) setFileMessage({ kind: "info", text: "These shortcuts already match yours." });
      else setReview({ title: "Import shortcuts", message: `Changes from ${input.name}`, action: "Apply changes", changes });
    } catch (e) {
      const reason = e instanceof TypeError ? "Choose a UTF-8 TOML file." : (e as Error).message;
      setFileMessage({ kind: "danger", text: `Could not import shortcuts. ${reason}` });
    } finally {
      setBusy(false);
    }
  }

  async function exportFile() {
    setBusy(true);
    setFileMessage(null);
    try {
      const result = await api.exportShortcuts();
      if ("path" in result) {
        if (result.path) setFileMessage({ kind: "ok", text: `Shortcuts exported to ${result.path}` });
      } else {
        const link = document.createElement("a");
        link.href = URL.createObjectURL(new Blob([result.text], { type: "application/toml" }));
        link.download = "amberkit-shortcuts.toml";
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      }
    } catch (e) {
      setFileMessage({ kind: "danger", text: `Could not export shortcuts. ${(e as Error).message}` });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="shortcut-table">
      {!filtered && (
        <div className="shortcut-tools">
          <input hidden type="file" accept=".toml" ref={file} onChange={(e) => {
            const input = e.target.files?.[0];
            e.target.value = "";
            if (input) void importFile(input);
          }} />
          <button className="btn small" disabled={busy} onClick={() => file.current?.click()}><Upload size={13} /> Import…</button>
          <button className="btn small" disabled={busy} onClick={exportFile}><Download size={13} /> Export…</button>
          <span className="grow" />
          <button className="btn small" disabled={busy || !differences(defaults).length} onClick={() => setReview({
            title: "Reset keyboard shortcuts", message: "Restore these shortcuts to their defaults.", action: "Reset all", changes: defaults,
          })}><RotateCcw size={13} /> Reset all</button>
        </div>
      )}
      {fileMessage && (
        <div role="status" className={`msg msg-${fileMessage.kind}`}>
          <span className="grow">{fileMessage.text}</span>
          <button className="icon-btn" aria-label="Dismiss" onClick={() => setFileMessage(null)}><X size={13} /></button>
        </div>
      )}
      {groups.map((g) => (
        <div key={g}>
          <div className="shortcut-group"><Eyebrow small>{g.toUpperCase()}</Eyebrow></div>
          {shortcuts.filter((s) => s.group === g).map((s) => {
            const active = recording === s.id;
            const current = keys[s.id];
            return (
              <div key={s.id} className="shortcut-row">
                <span>{s.label}</span>
                <span className="grow" />
                {!wired.has(s.id) && <span className="unwired">NOT WIRED</span>}
                <button
                  className={`btn small shortcut-key${active ? " recording" : ""}`}
                  disabled={busy}
                  aria-label={`Change shortcut for ${s.label}, ${active ? "press a key" : current || "unassigned"}`}
                  aria-pressed={active}
                  title={active ? "Press Esc to cancel" : `Change shortcut for ${s.label}`}
                  onClick={(e) => {
                    e.currentTarget.focus();
                    setRecording(active ? "" : s.id);
                  }}
                  onBlur={() => setRecording("")}
                  onKeyDown={(e) => capture(e, s)}
                >
                  {active ? "Press keys… (Esc cancels)" : <KeyCaps keys={current} />}
                </button>
                <button className="icon-btn" disabled={busy || !current} title="Clear shortcut" aria-label={`Clear shortcut for ${s.label}`} onClick={() => assign(s, "")}>
                  <X size={14} />
                </button>
                <button className="icon-btn" disabled={busy || current === s.keys} title={`Restore default (${s.keys})`} aria-label={`Restore default for ${s.label}`} onClick={() => assign(s, s.keys)}>
                  <RotateCcw size={14} />
                </button>
              </div>
            );
          })}
        </div>
      ))}
      {review && (
        <Dialog title={review.title} onClose={() => setReview(null)} actions={<>
          <button className="btn" onClick={() => setReview(null)}>Cancel</button>
          <button className="btn primary" onClick={() => save(review.changes)}>{review.action}</button>
        </>}>
          <p>{review.message}</p>
          {differences(review.changes).map((s) => (
            <div className="shortcut-row" key={s.id}>
              <span className="grow">{s.label}</span>
              <KeyCaps keys={s.keys} />
              <ArrowRight size={14} />
              <KeyCaps keys={review.changes[`keyboard.${s.id}`]} />
            </div>
          ))}
        </Dialog>
      )}
    </div>
  );
}
