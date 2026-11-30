import type { Model, QueueItem } from "./types";

/** An engine build for this model and size that is waiting or running, if any. */
export function activeBuild(queue: QueueItem[], model: string, size?: [number, number]): QueueItem | undefined {
  return queue.find(
    (q) => q.engine && q.model === model && (q.state === "queued" || q.state === "running") && (!size || (q.size?.[0] === size[0] && q.size?.[1] === size[1])),
  );
}

/** Whether a job would use an engine already built for this GPU, TensorRT and precision: one of this size, or a
 *  dynamic one that takes it (its width and height are the largest it takes). */
export function hasEngine(model: Model | undefined, size: [number, number]): boolean {
  return !!model?.engines?.some(
    (e) =>
      e.usable !== false &&
      (e.dynamic ? e.width >= size[0] && e.height >= size[1] && Math.min(size[0], size[1]) >= 64 : e.width === size[0] && e.height === size[1]),
  );
}

/** How an engine is described: "1920×1080", or "any size up to 1920×1088" for a dynamic one. */
export const engineText = (e: { width: number; height: number; dynamic?: boolean }) =>
  e.dynamic ? `any size up to ${e.width}×${e.height}` : `${e.width}×${e.height}`;

/** Whether a licence is non-commercial (CC BY-NC and the like; not NCSA). */
export const nonCommercial = (licence: string) => /\bNC\b/.test(licence);

export const sizeText = (w: number, h: number) => `${w}×${h}`;

/** "1:05" from seconds. */
export function clock(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
