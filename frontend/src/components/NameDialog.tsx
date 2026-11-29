import { useState } from "react";
import { Dialog } from "./Dialog";

/** Asks for a name (and optionally a description), for saving a recipe, profile or filter. */
export function NameDialog({
  title,
  label = "Name",
  initial = "",
  description,
  confirm = "Save",
  note,
  onSubmit,
  onClose,
}: {
  title: string;
  label?: string;
  initial?: string;
  /** Shown as a second box when given (even ""). */
  description?: string;
  confirm?: string;
  note?: string;
  onSubmit: (name: string, description: string) => void;
  onClose: () => void;
}) {
  const [name, setName] = useState(initial);
  const [desc, setDesc] = useState(description ?? "");
  const ok = name.trim().length > 0;
  const submit = () => ok && onSubmit(name.trim(), desc.trim());
  return (
    <Dialog
      title={title}
      onClose={onClose}
      actions={
        <>
          <button className="btn" onClick={onClose}>
            Cancel
          </button>
          <button className="btn primary" disabled={!ok} onClick={submit}>
            {confirm}
          </button>
        </>
      }
    >
      <label className="field">
        <span>{label}</span>
        <input
          className="input"
          autoFocus
          value={name}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              submit();
            }
          }}
        />
      </label>
      {description !== undefined && (
        <label className="field">
          <span>Description</span>
          <textarea className="input" rows={2} value={desc} onChange={(e) => setDesc(e.target.value)} />
        </label>
      )}
      {note && <p className="help">{note}</p>}
    </Dialog>
  );
}
