// Run with `npm test`. Checks scrub bar bounds and mapping when zoomed to a trim.
import assert from "node:assert/strict";
import { test } from "node:test";
import { chapterMarkers, clampFrame, frameFromFraction, framePercent, timelineRange, trimNotice } from "../src/lib/timeline.ts";

test("timeline range uses the whole file unless zoomed to a trim", () => {
  assert.deepEqual(timelineRange(1000, [200, 400], false), { start: 0, end: 999 });
  assert.deepEqual(timelineRange(1000, undefined, true), { start: 0, end: 999 });
  assert.deepEqual(timelineRange(1000, [200, 400], true), { start: 200, end: 400 });
  // Out-of-bounds trim endpoints are clamped to the file.
  assert.deepEqual(timelineRange(100, [-10, 500], true), { start: 0, end: 99 });
});

test("scrub bar mapping stays inside the zoomed trim range", () => {
  const range = timelineRange(2000, [1000, 1200], true);
  assert.equal(frameFromFraction(0, range), 1000);
  assert.equal(frameFromFraction(0.5, range), 1100);
  assert.equal(frameFromFraction(1, range), 1200);
  assert.equal(frameFromFraction(-0.5, range), 1000);
  assert.equal(frameFromFraction(1.5, range), 1200);
  assert.equal(clampFrame(500, range), 1000);
  assert.equal(clampFrame(1500, range), 1200);
  assert.equal(framePercent(1000, range), 0);
  assert.equal(framePercent(1100, range), 50);
  assert.equal(framePercent(1200, range), 100);
});

test("single-frame range avoids divide-by-zero", () => {
  const single = timelineRange(1000, [500, 500], true);
  assert.equal(frameFromFraction(0.25, single), 500);
  assert.equal(framePercent(500, single), 50);
});

test("only a partial output gets a trim warning, even for a restored range", () => {
  assert.equal(trimNotice(undefined, 100), "");
  assert.equal(trimNotice([0, 99], 100), "");
  assert.equal(trimNotice([0, 120], 100), "");
  assert.match(trimNotice([0, 98], 100), /frames 0–98/);
  assert.match(trimNotice([1, 99], 100), /frames 1–99/);
  assert.match(trimNotice([24, 24], 100, [24, 1]), /one frame at 0:01.000/);
  assert.match(trimNotice([1, 9], 100, undefined, ""), /click ×/);
  assert.match(trimNotice([1, 9], 100, undefined, "K"), /press K/);
  assert.match(trimNotice([12, 35], 100, [24, 1], "Shift+X"), /0:00.500–0:01.458.*Shift\+X/);
});

test("chapter markers follow the visible frames, including both trim endpoints", () => {
  const chapters = [0, 5, 10, 15, 20].map((frame) => ({ frame, title: String(frame) }));
  assert.deepEqual(chapterMarkers(chapters, timelineRange(21, [5, 15], true)), [
    { frame: 5, title: "5", percent: 0 },
    { frame: 10, title: "10", percent: 50 },
    { frame: 15, title: "15", percent: 100 },
  ]);
  assert.equal(chapterMarkers(chapters, { start: 0, end: 0 })[0].percent, 50);
  assert.deepEqual(chapterMarkers([], { start: 0, end: 100 }), []);
});
