import assert from "node:assert/strict";
import { test } from "node:test";
import { dropIndex, latestSourceJobs, queueOrder } from "../src/lib/queue.ts";
import type { QueueItem } from "../src/lib/types.ts";

const job = (id: string, state: QueueItem["state"] = "queued", depends: string[] = []): QueueItem => ({
  id, state, depends, source: "", name: id, kind: "video", route: "", progress: 0, detail: "",
});

test("a drop targets the gap above or below a waiting row, skipping history", () => {
  const { waiting, positions } = queueOrder([job("running", "running"), job("a"), job("old", "cancelled"), job("b"), job("c")]);
  assert.deepEqual(waiting.map((j) => j.id), ["a", "b", "c"]);
  assert.equal(positions.size, 3);
  const a = positions.get("a")!, b = positions.get("b")!, c = positions.get("c")!;
  assert.equal(dropIndex(c, a, false), 0);
  assert.equal(dropIndex(c, a, true), 1);
  assert.equal(dropIndex(a, c, false), 1);
  assert.equal(dropIndex(a, c, true), 2);
  assert.equal(dropIndex(a, b, false), null);
  assert.equal(dropIndex(c, b, true), null);
  assert.equal(dropIndex(b, b, true), null);
});

test("shared builds limit both drag positions and menu destinations", () => {
  const { positions } = queueOrder([
    job("done", "done"), job("e1"), job("e2"), job("other"),
    job("a", "queued", ["e1", "done", "e2"]), job("b", "queued", ["e1"]),
  ]);
  const e1 = positions.get("e1")!, e2 = positions.get("e2")!, a = positions.get("a")!, b = positions.get("b")!;
  assert.equal(e1.last, 2);
  assert.equal(a.first, 2);
  assert.equal(b.first, 1);
  assert.equal(dropIndex(e1, a, true), null);
  assert.equal(dropIndex(e1, a, false), 2);
  assert.equal(dropIndex(a, e2, false), null);
  assert.equal(dropIndex(b, e2, false), 1);
});

test("an old canceled row cannot hide a rerun moved above it", () => {
  const old = { ...job("j9", "cancelled"), source: "episode" };
  for (const state of ["queued", "running", "done"] as const) {
    const latest = { ...job("j10", state), source: "episode" };
    assert.equal(latestSourceJobs([latest, old]).episode, latest);
    assert.equal(latestSourceJobs([old, latest]).episode, latest);
  }
});
