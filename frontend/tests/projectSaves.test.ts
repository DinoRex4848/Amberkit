import assert from "node:assert/strict";
import { test } from "node:test";
import { ProjectSaves } from "../src/lib/projectSaves.ts";

const ok = { saved: "amberkit-project.json", message: "" };

test("a final save waits for an older autosave, even when the last edit was Undo", async () => {
  const saves = new ProjectSaves();
  const original = { name: "episode".repeat(12000) };
  saves.saved = JSON.stringify(original);
  const writes: string[] = [];
  let finish!: () => void;
  const wait = new Promise<void>((resolve) => { finish = resolve; });
  void saves.save({ name: "new" }, async () => {
    writes.push("new");
    await wait;
    return ok;
  });
  const last = saves.save(original, async () => { writes.push("original"); return ok; });
  await Promise.resolve();
  assert.deepEqual(writes, ["new"]);
  finish();
  assert.equal(await last, "");
  assert.deepEqual(writes, ["new", "original"]);
  assert.equal(await saves.save(original, async () => { throw new Error("duplicate"); }), "");
  assert.equal(saves.saved, JSON.stringify(original));
});

test("a failed save stays dirty and can be retried on close", async () => {
  const saves = new ProjectSaves();
  const state = { name: "one" };
  assert.equal(await saves.save(state, async () => ({ saved: "", message: "Read only" })), "Read only");
  assert.equal(await saves.save(state, async () => { throw new Error("Disconnected"); }), "Disconnected");
  assert.equal(await saves.save(state, async () => ok), "");
  assert.equal(saves.saved, JSON.stringify(state));
});
