import assert from "node:assert/strict";
import { test } from "node:test";
import { previewCrop } from "../src/lib/previewCrop.ts";

test("the source canvas uses the same 40-pixel crop on both sides of a cinema frame", () => {
  const rect = [40 / 1998, 0, 1918 / 1998, 1] as [number, number, number, number];
  assert.deepEqual(previewCrop(1998, 1080, rect), { region: [40, 0, 1918, 1080], size: [1918, 1080] });
  assert.deepEqual(previewCrop(1998, 1080, null), { region: [0, 0, 1998, 1080], size: [1998, 1080] });
});

test("uneven crops keep fractional offsets on reduced images", () => {
  const { region, size } = previewCrop(80, 60, [18 / 320, 4 / 240, 298 / 320, 224 / 240]);
  assert.deepEqual(region, [4.5, 1, 74.5, 56]);
  assert.deepEqual(size, [75, 56]);
});
