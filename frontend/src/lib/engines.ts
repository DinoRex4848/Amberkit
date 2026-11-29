import type { Model, QueueItem } from "./types";

/** An engine build for this model and size that is waiting or running, if any. */
export function activeBuild(queue: QueueItem[], model: string, size?: [number, number]): QueueItem | undefined {
  return queue.find(
    (q) => q.engine && q.model === model && (q.state === "queued" || q.state === "running") && (!size || (q.size?.[0] === size[0] && q.size?.[1] === size[1])),
  );
}

/** Whether a job would use an engine already built: same size, and built for this GPU, TensorRT and precision. */
export function hasEngine(model: Model | undefined, size: [number, number]): boolean {
  return !!model?.engines?.some((e) => e.width === size[0] && e.height === size[1] && e.usable !== false);
}

export const sizeText = (w: number, h: number) => `${w}×${h}`;

/** "1:05" from seconds. */
export function clock(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
