import type { QueueItem } from "./types";

export interface QueuePosition {
  index: number;
  first: number;
  last: number;
}

/** Indices count waiting jobs only. A shared build must precede its earliest user. */
export function queueOrder(queue: QueueItem[]) {
  const waiting = queue.filter((job) => job.state === "queued");
  const positions = new Map<string, QueuePosition>();
  waiting.forEach(({ id }, index) => positions.set(id, { index, first: 0, last: waiting.length - 1 }));
  for (const job of waiting) {
    const position = positions.get(job.id)!;
    for (const id of job.depends) {
      const build = positions.get(id);
      if (!build) continue; // Already running or finished.
      position.first = Math.max(position.first, build.index + 1);
      build.last = Math.min(build.last, position.index - 1);
    }
  }
  return { waiting, positions };
}

/** Convert a gap between rows to the slot the dragged job will occupy after removal. */
export function dropIndex(from: QueuePosition, over: QueuePosition, after: boolean): number | null {
  const index = over.index + Number(after) - Number(from.index < over.index);
  if (from.index === over.index || index === from.index || index < from.first || index > from.last) return null;
  return index;
}

/** A rerun can move above its own canceled row. Job IDs (j1, j2, …) still follow creation order. */
export function latestSourceJobs(queue: QueueItem[]) {
  const latest: Record<string, QueueItem> = {};
  for (const job of queue) {
    if (!job.source) continue;
    const previous = latest[job.source];
    if (!previous || Number(job.id.slice(1)) > Number(previous.id.slice(1))) latest[job.source] = job;
  }
  return latest;
}
