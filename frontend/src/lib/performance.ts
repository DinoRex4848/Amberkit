import type { ExportStats } from "./types";

export function diagnosis(stats?: ExportStats | null) {
  switch (stats?.limit) {
    case "warming": return ["Warming up", "Waiting for enough frames to compare both stages."];
    case "processing": return ["Processing limited", "FFmpeg usually has room for frames. Decoding, filters or the model may be setting the pace."];
    case "ffmpeg": return ["FFmpeg limited", "VapourSynth is often waiting to send frames. The encoder, muxer or disk may be setting the pace."];
    case "balanced": return ["Balanced", "Neither side clearly limits the job."];
    case "finishing": return ["Finishing", "VapourSynth sent the last frame. FFmpeg is finishing the file."];
    default: return ["", ""];
  }
}

export function memoryText(stats: ExportStats) {
  if (stats.vram == null || !stats.vramTotal) return "—";
  return `${(stats.vram / 1024).toFixed(1)} / ${(stats.vramTotal / 1024).toFixed(1)} GiB`;
}

/** Plot the actual elapsed time between samples, with zero fps at the baseline. */
export function speedGraph(history: ExportStats["history"]) {
  if (history.length < 2) return null;
  const start = history[0][0];
  const span = history[history.length - 1][0] - start;
  if (span < 1) return null;
  const peak = Math.max(...history.map(([, fps]) => fps));
  const points = history.map(([t, fps]) => `${((t - start) * 160 / span).toFixed(1)},${(29 - 26 * fps / (peak || 1)).toFixed(1)}`).join(" ");
  return { points, peak, seconds: Math.round(span) };
}
