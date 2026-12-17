import { useState } from "react";
import { CircleAlert, Cpu, FileWarning, Play, Recycle, TriangleAlert } from "lucide-react";
import type { StartCheck } from "../lib/types";
import { Checkbox, Eyebrow, Segmented } from "./controls";
import { Dialog } from "./Dialog";

export type StartPrompts = { lose: boolean; timing: boolean; existing: boolean; engines: boolean; inPlace: boolean };
export type ExistingAnswer = "skip" | "overwrite" | "rename";

/**
 * What starting the queue involves, confirmed before anything runs. Each part
 * is a prompt from prompts.toml (rule 16): losing HDR or tracks ("would_lose",
 * rule 8), outputs that already exist ("output_exists") and engines to build
 * ("engine_build"). Parts whose answer is remembered in Settings are not shown.
 */
export function StartDialog({
  check,
  ask,
  onStart,
  onClose,
}: {
  check: StartCheck;
  /** Which prompts to show. */
  ask: StartPrompts;
  onStart: (existing: ExistingAnswer, remember: boolean) => void;
  onClose: () => void;
}) {
  const [existing, setExisting] = useState<ExistingAnswer>("skip");
  const [remember, setRemember] = useState(false);
  const runnable = check.jobs - new Set(check.errors.map((e) => e.file)).size;
  const warnings = [...(ask.timing ? check.timingWarnings : []), ...(ask.lose ? check.warnings : [])];
  const askable =
    warnings.length > 0 ||
    (ask.existing && check.existing.length > 0) ||
    (ask.engines && check.engines.length > 0) ||
    (ask.inPlace && (check.inPlace?.length ?? 0) > 0);

  return (
    <Dialog
      title={`Start ${runnable} job${runnable === 1 ? "" : "s"}?`}
      icon={<Play size={17} className="accent-text" />}
      onClose={onClose}
      actions={
        <>
          {askable && (
            <span className="check-label">
              <Checkbox on={remember} onChange={setRemember} label="Remember my answers" />
              Remember my answers
            </span>
          )}
          <span className="grow" />
          <button className="btn" onClick={onClose}>
            Cancel
          </button>
          <button className="btn primary" disabled={runnable === 0} onClick={() => onStart(existing, remember)}>
            <Play size={14} /> Start
          </button>
        </>
      }
    >
      <div className="start-check">
        {check.errors.length > 0 && (
          <section>
            <Eyebrow small>
              <CircleAlert size={12} className="danger-text" /> LEFT OUT
            </Eyebrow>
            <ul>
              {check.errors.map((e, i) => (
                <li key={i}>
                  {e.file && <strong>{e.file}: </strong>}
                  {e.message}
                </li>
              ))}
            </ul>
          </section>
        )}
        {warnings.length > 0 && (
          <section>
            <Eyebrow small>
              <TriangleAlert size={12} className="warn-text" /> BEFORE YOU START
            </Eyebrow>
            <ul>
              {warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          </section>
        )}
        {ask.existing && check.existing.length > 0 && (
          <section>
            <Eyebrow small>
              <FileWarning size={12} className="warn-text" /> {check.existing.length === 1 ? "1 OUTPUT ALREADY EXISTS" : `${check.existing.length} OUTPUTS ALREADY EXIST`}
            </Eyebrow>
            <p className="muted small">{check.existing.slice(0, 4).join(", ")}{check.existing.length > 4 ? ` and ${check.existing.length - 4} more` : ""}</p>
            <Segmented
              value={existing}
              onChange={(v) => setExisting(v as ExistingAnswer)}
              options={[
                { value: "skip", label: "Skip them" },
                { value: "overwrite", label: "Replace them" },
                { value: "rename", label: "Keep both" },
              ]}
            />
          </section>
        )}
        {ask.inPlace && (check.inPlace?.length ?? 0) > 0 && (
          <section>
            <Eyebrow small>
              <FileWarning size={12} className="warn-text" /> {check.inPlace!.length === 1 ? "1 FILE IS EDITED IN PLACE" : `${check.inPlace!.length} FILES ARE EDITED IN PLACE`}
            </Eyebrow>
            <p className="small">
              {check.inPlace!.slice(0, 4).join(", ")}
              {check.inPlace!.length > 4 ? ` and ${check.inPlace!.length - 4} more` : ""}: their title and track names, languages and flags are changed in the
              files themselves. There is no copy to go back to.
            </p>
          </section>
        )}
        {(check.kept?.length ?? 0) > 0 && (
          <section>
            <Eyebrow small>
              <Recycle size={12} className="accent-text" /> {check.kept!.length === 1 ? "1 OUTPUT IS KEPT" : `${check.kept!.length} OUTPUTS ARE KEPT`}
            </Eyebrow>
            <p className="muted small">Made before with the same picture, so the picture is not made again:</p>
            <ul className="kept-list small">
              {check.kept!.slice(0, 6).map((k) => (
                <li key={k.file}>
                  <span>{k.output}</span>
                  <span className="muted">
                    {k.route === "done"
                      ? "already up to date: skipped"
                      : k.route === "rename"
                        ? "renamed"
                        : k.route === "names"
                          ? "names and flags updated in place"
                          : "tracks remuxed around its picture"}
                  </span>
                </li>
              ))}
              {check.kept!.length > 6 && <li className="muted">and {check.kept!.length - 6} more</li>}
            </ul>
          </section>
        )}
        {ask.engines && check.engines.length > 0 && (
          <section>
            <Eyebrow small>
              <Cpu size={12} className="accent-text" /> ENGINE TO BUILD FIRST
            </Eyebrow>
            <p className="small">
              {check.engines.join(", ")}. The model is prepared for this GPU and picture size once, which takes a few minutes. It is queued ahead of
              the jobs that need it.
            </p>
          </section>
        )}
      </div>
    </Dialog>
  );
}
