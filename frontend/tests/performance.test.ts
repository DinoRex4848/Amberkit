import assert from "node:assert/strict";
import { test } from "node:test";
import { diagnosis, memoryText, speedGraph } from "../src/lib/performance.ts";
import type { ExportStats } from "../src/lib/types.ts";

const stats: ExportStats = { overall: 10, seconds: 5, fps: 10, average: 10, history: [], final: false };

test("a diagnosis only appears when the worker has evidence for it", () => {
  assert.equal(diagnosis(stats)[0], "");
  assert.equal(diagnosis({ ...stats, limit: "processing" })[0], "Processing limited");
  assert.equal(diagnosis({ ...stats, limit: "ffmpeg" })[0], "FFmpeg limited");
  assert.equal(diagnosis({ ...stats, limit: "finishing" })[0], "Finishing");
});

test("missing memory readings differ from an idle GPU", () => {
  assert.equal(memoryText(stats), "—");
  assert.equal(memoryText({ ...stats, vram: 0, vramTotal: 16384 }), "0.0 / 16.0 GiB");
});

test("the graph uses elapsed time, handles zero speed and skips very short runs", () => {
  assert.equal(speedGraph([]), null);
  assert.equal(speedGraph([[2, 4], [2.1, 7]]), null);
  assert.deepEqual(speedGraph([[4, 0], [5, 5], [8, 10]]), {
    points: "0.0,29.0 40.0,16.0 160.0,3.0", peak: 10, seconds: 4,
  });
  assert.equal(speedGraph([[1, 0], [3, 0]])?.points, "0.0,29.0 160.0,29.0");
});
