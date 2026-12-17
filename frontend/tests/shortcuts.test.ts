import assert from "node:assert/strict";
import test from "node:test";
import { bindings, eventKeys, findShortcut, textEditingKey } from "../src/lib/shortcuts.ts";

const event = (key: string, options: Partial<KeyboardEvent> = {}) => ({ key, ...options }) as KeyboardEvent;
const defaults = [
  { id: "open_folder", keys: "Ctrl+O", label: "Open folder", group: "Project" },
  { id: "rescan", keys: "F5", label: "Rescan folder", group: "Project" },
];

test("edited, cleared and default keys drive both commands and hints", () => {
  const { actions, hint } = bindings(defaults, { "keyboard.rescan": "Ctrl+O", "keyboard.open_folder": "" });
  assert.equal(hint("open_folder"), "");
  assert.equal(hint("rescan"), " (Ctrl+O)");
  assert.equal(findShortcut(event("o", { ctrlKey: true }), actions)?.id, "rescan");
  assert.equal(findShortcut(event("F5"), actions), undefined);
  assert.equal(findShortcut(event("F5"), bindings(defaults, {}).actions)?.id, "rescan");
  assert.equal(findShortcut(event("Control", { ctrlKey: true }), actions), undefined);
});

test("recording uses the same key names as dispatch", () => {
  assert.equal(eventKeys(event(" ", {})), "Space");
  assert.equal(eventKeys(event("ArrowDown", { altKey: true })), "Alt+Down");
  assert.equal(eventKeys(event("z", { ctrlKey: true, shiftKey: true })), "Ctrl+Shift+Z");
  assert.equal(eventKeys(event("+", { ctrlKey: true, shiftKey: true })), "Ctrl+Shift+Plus");
  assert.equal(eventKeys(event("=", { ctrlKey: true })), "Ctrl+=");
  assert.equal(eventKeys(event("é", { ctrlKey: true, altKey: true })), "Ctrl+Alt+É");
  assert.equal(eventKeys(event("F12")), "F12");
  for (const key of ["F25", "Tab", "Escape", "Shift", "Alt", "Dead", "Process"]) assert.equal(eventKeys(event(key)), "");
  assert.equal(eventKeys(event("a", { isComposing: true })), "");
  assert.equal(eventKeys(event("@", { getModifierState: (key) => key === "AltGraph" })), "");
});

test("normal editing keys are protected in text fields even when reassigned", () => {
  for (const key of ["a", "c", "v", "x", "Z", "ArrowLeft", "Delete"]) {
    assert.ok(textEditingKey(event(key, { ctrlKey: true })));
  }
  assert.ok(textEditingKey(event("@", { ctrlKey: true, altKey: true })));
  assert.equal(textEditingKey(event("s", { ctrlKey: true })), false);
});
