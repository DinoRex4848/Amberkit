import { useEffect, useState } from "react";
import { BookOpen, CircleAlert, CircleCheck, Info, Save, SquarePen, SquareTerminal, TriangleAlert } from "lucide-react";
import { CommandDialog } from "./CommandDialog";
import { api } from "../lib/api";
import type { ArgProblem, CommandPreview, EncodePart, EncodeSimple, Encoder, Profile } from "../lib/types";
import { Eyebrow, Segmented, Select, Slider, Switch } from "./controls";
import { Dialog } from "./Dialog";

/**
 * Center editor for the Encode part. Simple mode is a short form, like a
 * HandBrake video tab. Advanced mode takes FFmpeg video arguments as text.
 * The arguments and every check come from the core, so the window and a
 * command line always agree on what a job will run.
 */
export function EncodeEditor({
  encode,
  encoders,
  onChange,
  showRules,
  onRulesSeen,
  profiles,
  onProfile,
  onSaveProfile,
  onPreview,
}: {
  encode: EncodePart;
  encoders: Encoder[];
  /** Changes are functions of the latest encode part, so a reply that arrives late never undoes a newer edit. */
  onChange: (fn: (e: EncodePart) => EncodePart) => void;
  /** Settings > Advanced: explain the rules the first time Advanced opens. */
  showRules: boolean;
  onRulesSeen: () => void;
  /** Saved encoder profiles: loading one copies its settings into this part. */
  profiles: Profile[];
  onProfile: (id: string) => void;
  onSaveProfile: () => void;
  /** The whole command for the selected file, or null when no file is selected. */
  onPreview: (() => Promise<CommandPreview>) | null;
}) {
  const [showCommand, setShowCommand] = useState(false);
  const [rulesOpen, setRulesOpen] = useState(false);
  const [generated, setGenerated] = useState<{ text: string; problems: ArgProblem[] }>({ text: "", problems: [] });
  const [advancedProblems, setAdvancedProblems] = useState<ArgProblem[]>([]);
  const simple = encode.simple;
  const enc = encoders.find((e) => e.id === simple.encoder) ?? encoders[0];

  // Simple mode: ask the core for the arguments and the card text, after a short
  // pause so dragging the quality slider does not send a request per step.
  useEffect(() => {
    if (encode.mode !== "simple") return;
    let live = true;
    const timer = window.setTimeout(() => {
      api
        .encodeSimple(simple)
        .then((r) => {
          if (!live) return;
          setGenerated({ text: r.text ?? "", problems: r.problems });
          const { title, summary } = r;
          if (r.ok && title && summary && (title !== encode.title || summary !== encode.summary)) {
            onChange((e) => ({ ...e, title, summary }));
          }
        })
        .catch(() => undefined);
    }, 120);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
    // Re-run when any Simple setting changes (compared by value).
  }, [encode.mode, JSON.stringify(simple)]);

  // Advanced mode: check the text as it is typed (after a short pause).
  useEffect(() => {
    if (encode.mode !== "advanced") return;
    const timer = window.setTimeout(() => {
      api
        .encodeCheck(encode.advanced)
        .then((r) => setAdvancedProblems(r.problems))
        .catch(() => undefined);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [encode.mode, encode.advanced]);

  const setSimple = (patch: Partial<EncodeSimple>) => onChange((e) => ({ ...e, simple: { ...e.simple, ...patch } }));

  const pickEncoder = (id: string) => {
    const next = encoders.find((e) => e.id === id);
    if (!next) return;
    // Switching encoder resets the settings whose meaning differs between encoders.
    setSimple({
      encoder: id,
      quality: next.quality_default,
      preset: next.preset_default,
      depth: next.depths.includes(simple.depth) ? simple.depth : next.depth_default,
      tune: "",
      rate: next.bitrate ? simple.rate : "quality",
      keep_hdr: next.hdr && simple.keep_hdr,
    });
  };

  const goAdvanced = (text: string) => {
    onChange((e) => ({ ...e, mode: "advanced", title: "FFmpeg arguments", summary: "Advanced", advanced: text }));
    if (showRules) setRulesOpen(true);
  };
  const setMode = (mode: "simple" | "advanced") => {
    if (mode === "advanced") goAdvanced(encode.advanced || generated.text);
    else onChange((e) => ({ ...e, mode }));
  };

  const presetIndex = Math.max(0, enc.presets.indexOf(simple.preset));
  const errors = advancedProblems.filter((p) => p.level === "error");
  const warns = advancedProblems.filter((p) => p.level === "warn");

  return (
    <div className="editor">
      <div className="bar">
        <div className="bar-title">
          <Eyebrow>ENCODE</Eyebrow>
          <h2>{encode.mode === "simple" ? `${encode.title} · ${encode.summary}` : "Advanced: FFmpeg video arguments"}</h2>
        </div>
        <Select
          label="Load an encoder profile"
          value=""
          options={[{ value: "", label: "Load a profile…" }, ...profiles.map((p) => ({ value: p.id, label: p.name }))]}
          onChange={(id) => id && onProfile(id)}
        />
        <button className="btn small" onClick={onSaveProfile} title="Save these settings as an encoder profile, to use in other recipes">
          <Save size={13} /> Save as profile
        </button>
        <button
          className="btn small"
          onClick={() => setShowCommand(true)}
          disabled={!onPreview}
          title={onPreview ? "The whole FFmpeg command a job would run for the selected file" : "Select a file to see its command"}
        >
          <SquareTerminal size={13} /> Show command
        </button>
        {encode.mode === "advanced" && (
          <button className="btn small" onClick={() => setRulesOpen(true)} title="Which FFmpeg options are allowed here">
            <BookOpen size={13} /> Rules
          </button>
        )}
        <Segmented<"simple" | "advanced">
          value={encode.mode}
          onChange={setMode}
          options={[
            { value: "simple", label: "Simple" },
            { value: "advanced", label: "Advanced" },
          ]}
        />
      </div>

      <div className="editor-body">
        {!encode.enabled && (
          <div className="msg msg-info banner">
            <Info size={14} />
            <span>Encoding is off for this recipe: the video is copied as it is. Turn Encode on in the recipe to use these settings.</span>
          </div>
        )}

        {encode.mode === "simple" ? (
          <div className="encode-simple">
            <div className="form">
              <Eyebrow small>ENCODER &amp; QUALITY</Eyebrow>
              <div className="form-row">
                <label>Video encoder</label>
                <Select label="Video encoder" value={enc.id} options={encoders.map((e) => ({ value: e.id, label: e.label }))} onChange={pickEncoder} />
              </div>

              {enc.bitrate && enc.quality_flag ? (
                <div className="form-row">
                  <label>Rate control</label>
                  <Segmented<"quality" | "bitrate">
                    value={simple.rate}
                    onChange={(rate) => setSimple({ rate })}
                    options={[
                      { value: "quality", label: "Constant quality" },
                      { value: "bitrate", label: "Average bitrate" },
                    ]}
                  />
                </div>
              ) : null}

              {simple.rate === "bitrate" && enc.bitrate ? (
                <div className="form-row">
                  <label>Average bitrate</label>
                  <span className="number-field">
                    <input
                      className="input num"
                      type="number"
                      min={100}
                      max={200000}
                      step={100}
                      value={simple.bitrate}
                      aria-label="Average bitrate"
                      onChange={(e) => setSimple({ bitrate: Math.max(100, Math.min(200000, Number(e.target.value) || 100)) })}
                    />
                    <span className="muted">kb/s</span>
                  </span>
                </div>
              ) : enc.quality_flag ? (
                <div className="form-row form-slider">
                  <Slider
                    label={`Quality (${enc.quality_flag.replace("-", "").toUpperCase()})`}
                    min={enc.quality_min}
                    max={enc.quality_max}
                    value={simple.quality}
                    onChange={(quality) => setSimple({ quality })}
                  />
                  <div className="slider-ends">
                    <span>Better quality, bigger files</span>
                    <span>Smaller files</span>
                  </div>
                  <p className="help">{enc.quality_hint}</p>
                </div>
              ) : (
                <div className="form-row">
                  <p className="help">{enc.quality_hint}</p>
                </div>
              )}

              {enc.presets.length > 0 && (
                <div className="form-row form-slider">
                  <Slider
                    label="Speed preset"
                    min={0}
                    max={enc.presets.length - 1}
                    value={presetIndex}
                    display={simple.preset}
                    onChange={(i) => setSimple({ preset: enc.presets[i] })}
                  />
                  <div className="slider-ends">
                    <span>Slower, smaller files</span>
                    <span>Faster</span>
                  </div>
                </div>
              )}
            </div>

            <div className="form">
              <Eyebrow small>PICTURE &amp; OUTPUT</Eyebrow>
              <div className="form-row">
                <label>Bit depth</label>
                <Segmented<string>
                  value={String(simple.depth)}
                  onChange={(d) => setSimple({ depth: Number(d) })}
                  options={enc.depths.map((d) => ({ value: String(d), label: `${d}-bit` }))}
                />
              </div>

              {enc.tunes.length > 0 && (
                <div className="form-row">
                  <label>Tune</label>
                  <Select
                    label="Tune"
                    value={simple.tune}
                    options={[{ value: "", label: "None" }, ...enc.tunes.map((t) => ({ value: t, label: t[0].toUpperCase() + t.slice(1) }))]}
                    onChange={(tune) => setSimple({ tune })}
                  />
                </div>
              )}

              <div className="form-row">
                <label>
                  Keep HDR
                  <span className="help">
                    Carries an HDR source's mastering display and light-level metadata into the encode, so players show it as it was graded. Color
                    tags are kept either way.
                  </span>
                </label>
                <Switch
                  on={enc.hdr && simple.keep_hdr}
                  disabled={!enc.hdr}
                  onChange={(keep_hdr) => setSimple({ keep_hdr })}
                  label="Keep HDR"
                />
              </div>
              {!enc.hdr && (
                <div className="msg msg-warn">
                  <TriangleAlert size={14} />
                  <span>{enc.label} cannot carry HDR. HDR sources will be converted, and Amberkit will say so before the job starts.</span>
                </div>
              )}

              <div className="args-box">
                <div className="args-head">
                  <Eyebrow small>FFMPEG VIDEO ARGUMENTS</Eyebrow>
                  <span className="grow" />
                  <button className="btn small" onClick={() => goAdvanced(generated.text)}>
                    <SquarePen size={13} /> Edit in Advanced
                  </button>
                </div>
                {generated.problems.length > 0 ? (
                  <div className="msg msg-danger">
                    <CircleAlert size={14} />
                    <span>{generated.problems[0].message}</span>
                  </div>
                ) : (
                  <code className="args">{generated.text}</code>
                )}
              </div>
            </div>
          </div>
        ) : (
          <div className="encode-advanced">
            <div className="arg-status">
              {errors.length === 0 && warns.length === 0 && encode.advanced.trim() && (
                <div className="msg msg-ok">
                  <CircleCheck size={14} />
                  <span>No problems found. Every option is on the list of video options Amberkit allows.</span>
                </div>
              )}
              {[...errors, ...warns].map((p, i) => (
                <div key={i} className={p.level === "error" ? "msg msg-danger" : "msg msg-warn"}>
                  {p.level === "error" ? <CircleAlert size={14} /> : <TriangleAlert size={14} />}
                  <span>
                    {p.token && <code>{p.token}</code>} {p.message}
                    {p.level === "error" && i === errors.length - 1 && " A job cannot start until this is fixed."}
                  </span>
                </div>
              ))}
            </div>
            <textarea
              className="input mono args-input"
              spellCheck={false}
              aria-label="FFmpeg video arguments"
              placeholder="-c:v libx265 -crf 20 -preset slow -pix_fmt yuv420p10le"
              value={encode.advanced}
              onChange={(e) => {
                const advanced = e.target.value;
                onChange((part) => ({ ...part, advanced }));
              }}
            />
          </div>
        )}
      </div>

      {showCommand && onPreview && <CommandDialog load={onPreview} onClose={() => setShowCommand(false)} />}
      {rulesOpen && (
        <Dialog
          title="Advanced encoding: video options only"
          icon={<TriangleAlert size={17} className="warn-text" />}
          onClose={() => setRulesOpen(false)}
          actions={
            <button
              className="btn primary"
              onClick={() => {
                setRulesOpen(false);
                if (showRules) onRulesSeen();
              }}
            >
              I understand
            </button>
          }
        >
          <p>
            This box is for the FFmpeg options that encode the <strong>video stream</strong>. Amberkit adds the rest of the command itself.
          </p>
          <div className="rules">
            <div>
              <Eyebrow small>ALLOWED</Eyebrow>
              <p>
                Video codec and its settings: <code>-c:v</code>, <code>-crf</code>, <code>-b:v</code>, <code>-preset</code>, <code>-tune</code>,{" "}
                <code>-pix_fmt</code>, <code>-vf</code>, and encoder options such as <code>-x265-params</code>.
              </p>
            </div>
            <div>
              <Eyebrow small>NOT ALLOWED</Eyebrow>
              <ul>
                <li>
                  Other streams: <code>-c:a</code>, <code>-c:s</code>, <code>-b:a</code>, <code>-an</code>, <code>-sn</code>, <code>-map</code>,{" "}
                  <code>-metadata</code>. Audio, subtitles, fonts, chapters, and cover art are set in Tracks, titles in Metadata.
                </li>
                <li>
                  A bare <code>-c</code>, which applies to every stream. Write <code>-c:v</code>.
                </li>
                <li>
                  Inputs, outputs and file names: <code>-i</code>, <code>-y</code>, <code>-f</code>, <code>out.mkv</code>, and settings that read or write files, such as{" "}
                  <code>stats=</code> in <code>-x265-params</code>. Amberkit chooses these.
                </li>
                <li>
                  Any option not on Amberkit's list of video options, and <code>-c:v copy</code>: to keep the video as it is, switch Encode off.
                </li>
              </ul>
            </div>
          </div>
          <p className="help">Anything not allowed is listed above the box as you type. You can read this again with the Rules button.</p>
        </Dialog>
      )}
    </div>
  );
}
