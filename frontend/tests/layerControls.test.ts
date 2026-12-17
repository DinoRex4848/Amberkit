import assert from "node:assert/strict";
import { test } from "node:test";
import { layerControls, renameSetting } from "../src/lib/layerControls.ts";

test("choice help and conditional settings follow the selected mode without resetting values", () => {
  const base = { min: 0, max: 100, step: 1 };
  const mode = {
    ...base, id: "mode", label: "Mode", kind: "choice" as const, value: "chroma",
    options: [
      { value: "chroma", label: "Chroma only", help: "After Model" },
      { value: "dcp", label: "DCP correction", help: "First" },
    ],
  };
  const strength = { ...base, id: "strength", label: "Strength", value: 35 };
  const color = { ...base, id: "color_only", label: "Color only", value: true, show_if: { mode: "dcp" } };
  const layer = { settings: [mode, strength, color], help: "Default" };
  assert.deepEqual(layerControls(layer), { settings: [mode, strength], help: "After Model" });
  mode.value = "dcp";
  assert.deepEqual(layerControls(layer), { settings: [mode, strength, color], help: "First" });
  assert.equal(layerControls(layer).settings[2].value, true);
  const renamed = renameSetting(layer.settings, 0, "method");
  assert.deepEqual(renamed[2].show_if, { method: "dcp" });
  assert.equal(layerControls({ ...layer, settings: renamed }).settings.length, 3);
  assert.equal(layerControls({ ...layer, settings: [strength] }).help, "Default");
});
