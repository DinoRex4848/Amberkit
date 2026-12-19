import { diagnosis, memoryText, speedGraph } from "../lib/performance";
import { useProgress } from "../lib/progress";
import type { ExportStats, QueueItem } from "../lib/types";

function Usage({ label, text, percent, hint }: { label: string; text: string; percent?: number; hint: string }) {
  return (
    <div className="usage" title={hint}>
      <span>{label}</span>
      <span className="meter">{percent != null && <i style={{ width: `${Math.min(100, percent)}%` }} />}</span>
      <strong className="num">{text}</strong>
    </div>
  );
}

const percent = (n?: number) => n == null ? "—" : `${Math.round(n)}%`;
const fps = (n: number) => `${n.toFixed(1)} fps`;

export function PerformanceReport({ job, saved }: { job: QueueItem; saved?: ExportStats | null }) {
  const live = useProgress().jobs[job.id]?.performance;
  const running = job.state === "running";
  const stats = running ? live ?? saved : saved;
  if (!stats) return null;
  const [label, hint] = diagnosis(stats);
  const graph = speedGraph(stats.history);
  const device = stats.gpuName || "NVIDIA GPU";
  return (
    <section className="performance" aria-label="Export performance">
      <div className="perf-heading">
        <strong>{stats.final ? "Export averages" : running ? "Live performance" : "Last readings"}</strong>
        {label && <span className="perf-limit" title={hint}>{label}</span>}
        <span className="grow" />
        <span className="perf-device" title="Hardware usage includes other programs on this computer.">
          System usage{stats.gpuName && ` · ${stats.gpuName}`}
        </span>
      </div>
      <div className="perf-speeds">
        <div title="Average output speed since the export started">Overall<strong className="num">{fps(stats.overall)}</strong></div>
        {stats.vsFps != null && <div title="Frames delivered to FFmpeg per second, including time spent waiting">VS delivery<strong className="num">{fps(stats.vsFps)}</strong></div>}
        <div title="Frames reported by FFmpeg per second">FFmpeg output<strong className="num">{fps(stats.final ? stats.average : stats.fps)}</strong></div>
        {stats.wait != null && (
          <div title="Estimated share of processing time spent waiting to send frames to FFmpeg, allowing for normal transfer time">
            FFmpeg wait<strong className="num">{percent(stats.wait)}</strong>
          </div>
        )}
        {graph && (
          <svg viewBox="0 0 160 32" preserveAspectRatio="none" role="img" aria-label="Recent FFmpeg output speed">
            <title>FFmpeg output over the last {graph.seconds} seconds · peak {fps(graph.peak)}</title>
            <polygon fill="var(--accent-soft)" points={`0,32 ${graph.points} 160,32`} />
            <polyline fill="none" stroke="var(--accent)" strokeWidth="1.5" vectorEffect="non-scaling-stroke" points={graph.points} />
          </svg>
        )}
      </div>
      <div className="perf-hardware">
        <Usage label="CPU" percent={stats.cpu} text={percent(stats.cpu)} hint="System-wide CPU usage across all cores" />
        <Usage label="GPU" percent={stats.gpu} text={percent(stats.gpu)} hint={`${device} · GPU activity across all programs. Dedicated video encoding is measured separately by the driver.`} />
        <Usage label="VRAM" text={memoryText(stats)} hint={`${device} · used and total video memory`}
          percent={stats.vram != null && stats.vramTotal ? 100 * stats.vram / stats.vramTotal : undefined} />
      </div>
    </section>
  );
}
