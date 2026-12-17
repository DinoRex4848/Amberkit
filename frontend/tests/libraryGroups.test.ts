import assert from "node:assert/strict";
import { test } from "node:test";
import { dropChange } from "../src/lib/libraryGroups.ts";

test("items can drop on headings or on either side of another item", () => {
  const item = { kind: "item", id: "crop" } as const;
  assert.equal(dropChange(item, { group: "a", item: "crop", after: true }), null);
  for (const after of [true, false]) {
    assert.deepEqual(dropChange(item, { group: "a", item: "resize", after }),
      { action: "move", item: "crop", group: "a", anchor: "resize", after });
  }
  assert.deepEqual(dropChange(item, { group: "b", after: true }),
    { action: "move", item: "crop", group: "b", anchor: undefined, after: true });
});

test("groups move alongside other groups, never inside them or above Ungrouped", () => {
  const group = { kind: "group", id: "a" } as const;
  assert.equal(dropChange(group, { group: "b", item: "crop", after: false }), null);
  assert.equal(dropChange(group, { group: "ungrouped", after: false }), null);
  assert.equal(dropChange(group, { group: "a", after: false }), null);
  assert.deepEqual(dropChange(group, { group: "b", after: false }),
    { action: "reorder", group: "a", anchor: "b", after: false });
});
