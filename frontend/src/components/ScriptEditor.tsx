import { useState } from "react";
import { CircleAlert, CircleCheck, FlaskConical, Info, Plus, Save, SaveAll, ShieldAlert, Trash2, X } from "lucide-react";
import type { FilterEntry, FilterTest, Layer, LayerSetting } from "../lib/types";
import { renameSetting } from "../lib/layerControls";
import { CodeEditor } from "./CodeEditor";
import { Eyebrow, Select, Switch } from "./controls";

/** Words a setting cannot be called: Python's own, and the names the script already uses. */
const RESERVED = new Set([
  "False", "None", "True", "and", "as", "assert", "async", "await", "break", "class", "continue", "def", "del", "elif", "else", "except",
  "finally", "for", "from", "global", "if", "import", "in", "is", "lambda", "nonlocal", "not", "or", "pass", "raise", "return", "try",
  "while", "with", "yield", "clip", "core", "vs", "before", "original", "source_xyz",
]);

/** Why a setting's name cannot be used in the script, or "". */
function nameProblem(id: string, others: string[]): string {
  if (!id) return "Give it a name.";
  if (/^\d/.test(id)) return "A name cannot start with a digit.";
  if (RESERVED.has(id)) return `${id} is a word Python or the script already uses.`;
  if (others.includes(id)) return "Another setting has this name.";
  return "";
}

/** A comma-separated list typed as text: read when the box is left, so a trailing comma can be typed. */
function ListInput({ value, onCommit, placeholder, title }: { value: string[]; onCommit: (items: string[]) => void; placeholder?: string; title?: string }) {
  const joined = value.join(", ");
  const [text, setText] = useState(joined);
  const [editing, setEditing] = useState(false);
  const commit = () => {
    setEditing(false);
    const items = text.split(",").map((v) => v.trim()).filter(Boolean);
    onCommit(items);
    setText(items.join(", "));
  };
  return (
    <input
      className="input cell-input"
      placeholder={placeholder}
      title={title}
      value={editing ? text : joined}
      onFocus={() => {
        setText(joined);
        setEditing(true);
      }}
      onChange={(e) => setText(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => e.key === "Enter" && (e.currentTarget as HTMLInputElement).blur()}
    />
  );
}

const KINDS = [
  { value: "number", label: "Slider" },
  { value: "toggle", label: "Switch" },
  { value: "choice", label: "List" },
];

/**
 * Center editor for a VS filter layer: its script, the settings it shows on the layer, and what it needs.
 * The layer is the recipe's own copy; Save writes it back to the user's saved filter, Save as makes a new one.
 */
export function ScriptEditor({
  layer,
  filters,
  sourceName,
  onChange,
  onTest,
  onTrust,
  onSave,
  onSaveAs,
  onClose,
}: {
  layer: Layer;
  filters: FilterEntry[];
  sourceName?: string;
  onChange: (patch: Partial<Layer>) => void;
  onTest: () => Promise<FilterTest | null>;
  onTrust: () => void;
  onSave: () => void;
  onSaveAs: () => void;
  onClose: () => void;
}) {
  // A test's result keeps the file, script and settings it ran with: selecting another file or editing the
  // script afterward must not make an old result look like a new one.
  const [test, setTest] = useState<(FilterTest & { file?: string; ran: string }) | null>(null);
  const ranWith = JSON.stringify({ code: layer.code, settings: layer.settings, format: layer.format });
  const stale = test !== null && (test.ran !== ranWith || test.file !== sourceName);
  const [testing, setTesting] = useState(false);
  const saved = filters.find((f) => f.id === layer.filter);
  const settings = layer.settings;
  const setSettings = (next: LayerSetting[]) => onChange({ settings: next });
  const patchSetting = (i: number, patch: Partial<LayerSetting>) => setSettings(settings.map((s, j) => (j === i ? { ...s, ...patch } : s)));

  const runTest = async () => {
    setTesting(true);
    const file = sourceName;
    const ran = ranWith;
    const result = await onTest();
    setTest(result ? { ...result, file, ran } : null);
    setTesting(false);
  };

  const addSetting = () => {
    let n = settings.length + 1;
    while (settings.some((s) => s.id === `setting${n}`)) n++;
    setSettings([...settings, { id: `setting${n}`, label: `Setting ${n}`, kind: "number", min: 0, max: 10, step: 1, value: 1 }]);
  };

  const changeKind = (i: number, kind: LayerSetting["kind"]) => {
    const s = settings[i];
    const value = kind === "toggle" ? false : kind === "choice" ? (s.options?.[0]?.value ?? "a") : 0;
    patchSetting(i, { kind, value, options: kind === "choice" ? (s.options?.length ? s.options : [{ value: "a", label: "a" }, { value: "b", label: "b" }]) : undefined });
  };

  return (
    <div className="editor">
      <div className="bar">
        <div className="bar-title">
          <Eyebrow>VS FILTER</Eyebrow>
          <h2>{layer.title}</h2>
        </div>
        <button className="btn small" onClick={runTest} disabled={testing || !sourceName} title={sourceName ? `Run the filters up to this one on ${sourceName}, one frame from the middle` : "Select a file to test on"}>
          <FlaskConical size={13} /> {testing ? "Testing…" : "Test"}
        </button>
        <button
          className="btn small"
          onClick={onSave}
          disabled={!saved || saved.builtin}
          title={saved && !saved.builtin ? `Save the changes to your ${saved.name} filter` : "Built-in and one-off scripts are saved with Save as a new filter"}
        >
          <Save size={13} /> Save filter
        </button>
        <button className="btn small" onClick={onSaveAs} title="Save this script and its settings as a VS filter of your own, to add to other recipes">
          <SaveAll size={13} /> Save as a new filter
        </button>
        <button className="icon-btn" onClick={onClose} title="Back to the preview" aria-label="Close the script editor">
          <X size={16} />
        </button>
      </div>

      <div className="editor-body script-editor">
        {layer.untrusted && (
          <div className="msg msg-warn banner">
            <ShieldAlert size={14} />
            <span className="grow">
              This script came in a project or recipe file, not from your filters, and has not run on this computer. A script can do anything your
              account can. Read it, and trust it only if you know where it came from. Until then, Test and Start refuse to run it.
            </span>
            <button className="btn small" onClick={onTrust}>
              Trust this script
            </button>
          </div>
        )}
        <div className="msg msg-info banner">
          <Info size={14} />
          <span>
            {saved?.builtin
              ? `This layer is the recipe's own copy of the built-in ${saved.name} filter. Changes stay in this recipe; Save as a new filter keeps them for other recipes.`
              : saved
                ? `A copy of your ${saved.name} filter (version ${layer.version ?? 1}). Save filter updates the saved one; recipes using it are asked whether to take the new version.`
                : "A one-off script: it lives in this recipe. Save as a new filter to reuse it."}{" "}
            The picture arrives as <code>clip</code>; leave the result in <code>clip</code>. Each setting is a variable of its name.
          </span>
        </div>

        <label className="field script-name">
          <span>Layer name</span>
          <input className="input" value={layer.title} onChange={(e) => onChange({ title: e.target.value })} />
        </label>

        <CodeEditor label="VapourSynth script" value={layer.code ?? ""} onChange={(code) => onChange({ code })} errorLine={test && !stale && !test.ok && test.layer === layer.title ? test.line : undefined} />

        {test && (
          <div className={stale ? "msg msg-info" : test.ok ? "msg msg-ok" : "msg msg-danger"}>
            {stale ? <Info size={14} /> : test.ok ? <CircleCheck size={14} /> : <CircleAlert size={14} />}
            <span>
              {test.ok
                ? `It ran on ${test.file}, frame ${test.frame}: ${test.width}×${test.height}, ${test.format}, ${test.frames} frames.`
                : test.message}
              {stale && ` That was before ${test.file !== sourceName ? `you selected ${sourceName ?? "another file"}` : "the script or its settings changed"}: press Test to run it again.`}
            </span>
          </div>
        )}

        <section className="script-section">
          <div className="section-head">
            <Eyebrow small>SETTINGS ON THE LAYER</Eyebrow>
            <span className="grow" />
            <button className="btn small" onClick={addSetting}>
              <Plus size={13} /> Add a setting
            </button>
          </div>
          {settings.every((s) => s.preview_source) ? (
            <p className="help">No settings: the layer shows only its switch. Add one to give the script a slider, switch or list.</p>
          ) : (
            <div className="table-scroll">
              <table className="table settings-table">
                <thead>
                  <tr>
                    <th>Name in the script</th>
                    <th>Label</th>
                    <th>Kind</th>
                    <th>Range / choices</th>
                    <th>Value</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {settings.map((s, i) => s.preview_source ? null : (
                    <tr key={i}>
                      <td>
                        <input
                          className={nameProblem(s.id, settings.filter((_, j) => j !== i).map((x) => x.id)) ? "input cell-input mono invalid" : "input cell-input mono"}
                          value={s.id}
                          title={nameProblem(s.id, settings.filter((_, j) => j !== i).map((x) => x.id)) || "The name the script uses for this setting"}
                          aria-invalid={Boolean(nameProblem(s.id, settings.filter((_, j) => j !== i).map((x) => x.id)))}
                          onChange={(e) => {
                            const id = e.target.value.replace(/[^\w]/g, "");
                            // "Switched off at 0 by" follows the setting when it is renamed.
                            onChange({ settings: renameSetting(settings, i, id), ...(layer.bypass && layer.bypass === s.id ? { bypass: id } : {}) });
                          }}
                        />
                      </td>
                      <td>
                        <input className="input cell-input" value={s.label} onChange={(e) => patchSetting(i, { label: e.target.value })} />
                      </td>
                      <td>
                        <Select label="Kind" value={s.kind ?? "number"} options={KINDS} onChange={(k) => changeKind(i, k as LayerSetting["kind"])} />
                      </td>
                      <td>
                        {(s.kind ?? "number") === "number" ? (
                          <span className="range-cells">
                            <input className="input" type="number" value={s.min} onChange={(e) => patchSetting(i, { min: Number(e.target.value) })} aria-label="Lowest" />
                            <input className="input" type="number" value={s.max} onChange={(e) => patchSetting(i, { max: Number(e.target.value) })} aria-label="Highest" />
                            <input className="input" type="number" value={s.step} onChange={(e) => patchSetting(i, { step: Number(e.target.value) || 1 })} aria-label="Step" />
                          </span>
                        ) : s.kind === "choice" ? (
                          <ListInput
                            title="Choices, separated by commas"
                            value={(s.options ?? []).map((o) => o.value)}
                            onCommit={(items) => {
                              const options = items.map((v) => s.options?.find((o) => o.value === v) ?? { value: v, label: v });
                              patchSetting(i, { options, value: options.some((o) => o.value === s.value) ? s.value : (options[0]?.value ?? "") });
                            }}
                          />
                        ) : (
                          <span className="muted">On or off</span>
                        )}
                      </td>
                      <td>
                        {s.kind === "toggle" ? (
                          <Switch on={Boolean(s.value)} onChange={(v) => patchSetting(i, { value: v })} label="Value" />
                        ) : s.kind === "choice" ? (
                          <Select label="Value" value={String(s.value)} options={s.options ?? []} onChange={(v) => patchSetting(i, { value: v })} />
                        ) : (
                          <input className="input" type="number" value={Number(s.value)} step={s.step} onChange={(e) => patchSetting(i, { value: Number(e.target.value) })} aria-label="Value" />
                        )}
                      </td>
                      <td>
                        <button className="icon-btn" title="Remove this setting" aria-label="Remove this setting" onClick={() => setSettings(settings.filter((_, j) => j !== i))}>
                          <Trash2 size={14} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="script-section form">
          <Eyebrow small>HOW IT RUNS</Eyebrow>
          <div className="form-row">
            <label>
              Picture it receives
              <span className="help">What arrives in clip.</span>
            </label>
            <Select
              label="Picture it receives"
              value={layer.format ?? "any"}
              options={[
                { value: "any", label: "As it is (any format)" },
                { value: "yuv16", label: "16-bit YUV (what most filters expect)" },
              ]}
              onChange={(v) => onChange({ format: v as Layer["format"] })}
            />
          </div>
          <div className="form-row">
            <label>
              Picture it gives back
              <span className="help">Whatever the script leaves in clip, in any format: the next layer, or the encoder, converts it as it needs.</span>
            </label>
            <span className="muted output-facts">
              {test?.ok && !stale
                ? `${test.width}×${test.height}, ${test.format} (from the last test)`
                : layer.keeps_size
                  ? "The same size it received. Press Test to see its format."
                  : "Its size may change: Amberkit measures it before each job. Press Test to see it."}
            </span>
          </div>
          <div className="form-row">
            <label>Keeps the picture size</label>
            <Switch on={Boolean(layer.keeps_size)} onChange={(v) => onChange({ keeps_size: v })} label="Keeps the picture size" />
            <span className="help">Off if the script resizes or crops: Amberkit then measures the size it gives before a job.</span>
          </div>
          <div className="form-row">
            <label>Switched off at 0 by</label>
            <Select
              label="Switched off at 0 by"
              value={layer.bypass ?? ""}
              options={[{ value: "", label: "Nothing (always runs)" }, ...settings.filter((s) => (s.kind ?? "number") === "number").map((s) => ({ value: s.id, label: s.label }))]}
              onChange={(v) => onChange({ bypass: v })}
            />
          </div>
          <div className="form-row">
            <label>Needs plugins</label>
            <ListInput placeholder="for example: knlm, cas" value={layer.requires ?? []} onCommit={(requires) => onChange({ requires })} />
          </div>
        </section>
      </div>
    </div>
  );
}
