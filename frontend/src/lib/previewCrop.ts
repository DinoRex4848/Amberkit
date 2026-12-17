import type { PreviewFrame } from "./types";

/** Sample fractional edges after scaling. Only the destination canvas needs whole pixels. */
export function previewCrop(width: number, height: number, rect: PreviewFrame["sourceRect"]) {
  const [x, y, w, h] = rect ?? [0, 0, 1, 1];
  const region: [number, number, number, number] = [x * width, y * height, w * width, h * height];
  const size: [number, number] = [Math.max(1, Math.round(region[2])), Math.max(1, Math.round(region[3]))];
  return { region, size };
}
