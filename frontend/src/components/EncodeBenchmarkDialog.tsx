import { Fragment, useEffect, useMemo, useState } from "react";
import { Gauge } from "lucide-react";
import { api, type ApiError } from "../lib/api";
import { useProgress } from "../lib/progress";
import type { EncodeBenchInfo, QueueItem, Recipe } from "../lib/types";
import { Eyebrow } from "./controls";
import { Dialog } from "./Dialog";

const ACTIVE = ["queued", "running"];

/**
 * Encode > Benchmark the encoder (right-click the Encode card). Times the recipe's
 * encoder alone at the output size, on a few seconds of the selected file, and
 * shows it beside each model's own benchmark, so it is clear which side holds a
 * job back. The run itself is a queue job, so it never competes with an export.
 */
export function EncodeBenchmarkDialog({
  source,
  recipe,
  queue,
  onClose,
}: {
  source: { id: string; name: string } | null;
  recipe: Recipe;
  queue: QueueItem[];
  onClose: () => void;
}) {
  const [info, setInfo] = useState<EncodeBenchInfo | null>(null);
  const [problem, setProblem] = useState("");
  const [asking, setAsking] = useState(false);
  const live = useProgress();

  // Read again when a benchmark (the encoder's or a model's) finishes, to show the new figure.
  const finished = queue
    .filter((j) => (j.encodeBenchmark || j.benchmark) && j.state === "done")
    .map((j) => j.id)
    .join(",");
  const recipeKey = JSON.stringify(recipe.encode) + JSON.stringify(recipe.video);
  useEffect(() => {
    if (!source) return;
    let alive = true;
    api
      .encodeBenchmarkInfo(source.id, recipe)
      .then((r) => {
        if (!alive) return;
        setInfo(r);
        setProblem("");
      })
      .catch((e: ApiError) => alive && setProblem(e.message));
    return () => {
      alive = false;
    };
  }, [source?.id, recipeKey, finished]);

  const running = info ? queue.find((j) => j.encodeBenchmark && j.benchKey === info.key && ACTIVE.includes(j.state)) : undefined;
  const failed = info ? [...queue].reverse().find((j) => j.encodeBenchmark && j.benchKey === info.key && j.state === "failed") : undefined;
  const modelJob = (m: EncodeBenchInfo["models"][number]) =>
    queue.find((j) => j.benchmark && ACTIVE.includes(j.state) && j.name.includes(`${m.width}×${m.height}`) && j.name.includes(m.name));

  const run = () => {
    if (!source) return;
    setAsking(true);
    api
      .benchmarkEncode(source.id, recipe)
      .catch((e: ApiError) => setProblem(e.message))
      .finally(() => setAsking(false));
  };
  const benchmarkModel = (m: EncodeBenchInfo["models"][number]) =>
    api.benchmarkModel(m.model, m.width, m.height).catch((e: ApiError) => setProblem(e.message));

  const verdict = useMemo(() => {
    if (!info?.result) return "";
    const enc = info.result.fps;
    if (!info.models.length) {
      return "There is no model in this recipe, so the encoder sets the pace, along with decoding and any VS filters.";
    }
    const known = info.models.map((m) => m.fps);
    if (known.some((f) => !f)) return "Benchmark the model too, to see which of the two is slower.";
    const model = Math.min(...(known as number[]));
    if (enc < model * 0.93) {
      return `The encoder is the slower part. A job with these settings cannot run faster than about ${enc.toFixed(1)} fps, however fast the model is.`;
    }
    if (model < enc * 0.93) {
      return `The model is the slower part (${model.toFixed(1)} fps). The encoder keeps up with it.`;
    }
    return "The encoder and the model run at about the same speed, so either one can hold a job back.";
  }, [info]);

  const r = info?.result;
  const threads = navigator.hardwareConcurrency || 0;
  const progress = running ? live.jobs[running.id] : undefined;

  return (
    <Dialog
      title="Encoder benchmark"
      icon={<Gauge size={16} />}
      onClose={onClose}
      actions={
        <>
          <button className="btn" onClick={onClose}>
            Close
          </button>
          <button className="btn primary" onClick={run} disabled={!info || !!running || asking}>
            <Gauge size={13} /> {r ? "Run again" : "Run benchmark"}
          </button>
        </>
      }
    >
      {!source ? (
        <p>Select a file first: the benchmark encodes a few seconds of it.</p>
      ) : problem ? (
        <div className="msg msg-warn">
          <span>{problem}</span>
        </div>
      ) : !info ? (
        <p className="muted">Working out what to encode…</p>
      ) : (
        <>
          <p>
            Encodes {info.frames} frames from the middle of <strong>{info.file}</strong>, enlarged to the output size with a plain resize, and
            times the encoder on its own. The model and VS filters are left out.
          </p>
          <dl className="facts bench-facts">
            <dt>Output size</dt>
            <dd>
              {info.width}×{info.height} · {info.format.replace("YUV420P", "4:2:0 ")}-bit
            </dd>
            <dt>Encoder settings</dt>
            <dd>
              <code className="bench-args">{info.args}</code>
            </dd>
            <dt>Encoder</dt>
            {running ? (
              <dd>{running.state === "queued" ? "Waiting in the queue" : progress?.detail || running.detail}</dd>
            ) : r ? (
              <dd>
                <strong>{r.fps.toFixed(1)} fps</strong>
                {r.cores ? ` · about ${r.cores.toFixed(1)} CPU threads busy${threads ? ` of ${threads}` : ""}` : ""}
                {r.kbps ? ` · ${(r.kbps / 1000).toFixed(1)} Mb/s` : ""}
                <span className="muted">
                  {" "}
                  (on {r.source}, {r.when})
                </span>
              </dd>
            ) : (
              <dd className="muted">{failed ? `Failed: ${failed.detail}` : "Not measured yet"}</dd>
            )}
            {info.models.map((m) => (
              <Fragment key={`${m.model}${m.width}x${m.height}`}>
                <dt>{m.name}</dt>
                <dd>
                  {m.fps ? (
                    <>
                      <strong>{m.fps.toFixed(1)} fps</strong> at {m.width}×{m.height}
                    </>
                  ) : modelJob(m) ? (
                    "Benchmarking in the queue…"
                  ) : (
                    <>
                      <span className="muted">Not benchmarked at {m.width}×{m.height}</span>{" "}
                      <button className="btn small" onClick={() => benchmarkModel(m)}>
                        Benchmark it
                      </button>
                    </>
                  )}
                </dd>
              </Fragment>
            ))}
          </dl>
          {verdict && (
            <section>
              <Eyebrow small>WHAT THIS MEANS</Eyebrow>
              <p>{verdict}</p>
            </section>
          )}
          {r && (
            <p className="muted small">
              VS filters are not included. Those running on the CPU (denoisers like Deep Clean) share it with the encoder during a job, so a
              job with them can be slower than both figures. Encoding speed also depends on the picture: dark, grainy or busy scenes encode more
              slowly.
            </p>
          )}
        </>
      )}
    </Dialog>
  );
}
