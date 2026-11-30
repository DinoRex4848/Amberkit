import { Box, FolderOpen, Gauge, Pencil, RefreshCw, Trash2 } from "lucide-react";
import { engineText, nonCommercial } from "../lib/engines";
import type { Model } from "../lib/types";
import { Eyebrow, Tag } from "./controls";
import { Dialog } from "./Dialog";

/**
 * A model's details (Library > Models > Open): what it is, who made it and under what licence, where its file
 * is, and the engines built for it on this computer, with their speeds. The actions are the ones in its
 * right-click menu.
 */
export function ModelDialog({
  model,
  building,
  onClose,
  onRename,
  onShowFile,
  onBuildDynamic,
  onBenchmark,
  onDeleteEngines,
}: {
  model: Model;
  /** What its engine build in the queue is for ("1920×1080", "dynamic"), if one is waiting or running. */
  building: string;
  onClose: () => void;
  onRename: () => void;
  onShowFile: () => void;
  onBuildDynamic: () => void;
  onBenchmark: () => void;
  onDeleteEngines: () => void;
}) {
  const engines = model.engines ?? [];
  const hasDynamic = engines.some((e) => e.dynamic && e.usable !== false);
  const facts = [
    `${model.scale}× upscaler`,
    model.arch,
    `${model.precision.toUpperCase()} model`,
    model.islands ? `${model.islands} kept in 32-bit` : "",
    (model.multiple_of ?? 1) > 1 ? `sizes in multiples of ${model.multiple_of}` : "",
  ].filter(Boolean);

  return (
    <Dialog
      title={model.name}
      icon={<Box size={17} className="accent-text" />}
      onClose={onClose}
      wide
      actions={
        <>
          <button className="btn" onClick={onRename} title="Change its name and description">
            <Pencil size={13} /> Rename…
          </button>
          <span className="grow" />
          <button className="btn primary" onClick={onClose}>
            Close
          </button>
        </>
      }
    >
      <div className="dialog-sections">
        <section>
          <Eyebrow small>MODEL</Eyebrow>
          {model.description && <p>{model.description}</p>}
          <p className="muted small">{facts.join(" · ")}</p>
        </section>
        {(model.author || model.licence || model.page || model.source_url) && (
          <section>
            <Eyebrow small>MADE BY</Eyebrow>
            <p>
              {model.author || "Its author"}
              {model.licence && (
                <>
                  {" · "}
                  <Tag kind={nonCommercial(model.licence) ? "warn" : undefined} title="Licence">
                    {model.licence}
                  </Tag>
                </>
              )}
            </p>
            <p className="muted small">
              {[
                model.licence_url && (
                  <a key="l" href={model.licence_url} target="_blank" rel="noreferrer">
                    Read the licence
                  </a>
                ),
                model.page && (
                  <a key="p" href={model.page} target="_blank" rel="noreferrer">
                    The model&apos;s page
                  </a>
                ),
                model.source_url && (
                  <a key="s" href={model.source_url} target="_blank" rel="noreferrer">
                    Downloaded from
                  </a>
                ),
              ]
                .filter(Boolean)
                .flatMap((link, i) => (i ? [" · ", link] : [link]))}
            </p>
          </section>
        )}
        <section>
          <Eyebrow small>FILE</Eyebrow>
          <div className="row model-file">
            <span className="mono small grow" title={model.path}>
              {model.path || model.file}
            </span>
            <button className="btn small" onClick={onShowFile}>
              <FolderOpen size={13} /> Show in folder
            </button>
          </div>
        </section>
        <section>
          <Eyebrow small>ENGINES ON THIS COMPUTER</Eyebrow>
          {engines.length === 0 ? (
            <p className="muted small">None yet. One is built the first time a job uses this model, or build one now.</p>
          ) : (
            <table className="model-engines small">
              <tbody>
                {engines.map((e) => (
                  <tr key={`${e.dynamic ? "dyn" : ""}${e.width}x${e.height}${e.precision}${e.gpu}`} className={e.usable === false ? "muted" : undefined}>
                    <td>{engineText(e)}</td>
                    <td title={e.built_as && e.built_as !== e.precision ? "Built in 32-bit: the model did not work in 16-bit float" : undefined}>
                      {(e.built_as || e.precision).toUpperCase()}
                    </td>
                    <td>
                      {e.dynamic
                        ? Object.entries(e.benchmarks ?? {})
                            .map(([size, fps]) => `${size.replace("x", "×")}: ${fps.toFixed(1)} fps`)
                            .join(", ") || "Not benchmarked"
                        : e.fps
                          ? `${e.fps.toFixed(1)} fps`
                          : "Not benchmarked"}
                    </td>
                    <td className="muted">{e.usable === false ? "Not used (another GPU, TensorRT or precision)" : e.gpu}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {building && <p className="muted small">Building an engine ({building}) in the queue…</p>}
          <div className="row model-engine-actions">
            <button
              className="btn small"
              disabled={hasDynamic || !!building}
              title={hasDynamic ? "It has a dynamic engine already" : "One engine for any picture size up to 1920×1088, whatever Settings > Engine shapes says"}
              onClick={onBuildDynamic}
            >
              <RefreshCw size={13} /> Build a dynamic engine
            </button>
            <button className="btn small" onClick={onBenchmark} title="Measure its speed at 1920×1080 (or the open files' size)">
              <Gauge size={13} /> Benchmark
            </button>
            <button className="btn small" disabled={!engines.length} onClick={onDeleteEngines}>
              <Trash2 size={13} /> Delete its engines
            </button>
          </div>
        </section>
      </div>
    </Dialog>
  );
}
