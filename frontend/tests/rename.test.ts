// Run with `npm test` (Node's own test runner; Node 22.18 or newer reads TypeScript as it is).
import assert from "node:assert/strict";
import { test } from "node:test";
import { batchName, combine, episodeOf, hasCounter } from "../src/lib/rename.ts";

const file = (name: string, title = "") => ({ name, title });

test("a counter counts up from its start, padded to two digits", () => {
  const names = [0, 1, 2].map((i) => batchName("Attack on Titan S01E(1,25)", i));
  assert.deepEqual(names, ["Attack on Titan S01E01", "Attack on Titan S01E02", "Attack on Titan S01E03"]);
  assert.equal(batchName("Attack on Titan S02E(26,37)", 0), "Attack on Titan S02E26");
  assert.equal(batchName("Show E( 1 , 120 )", 4), "Show E005"); // as wide as the end
  assert.equal(batchName("Show (2019) S01E(1,3)", 0), "Show (2019) S01E01"); // no comma: kept as typed
});

test("episodes past a counter's end are not renamed", () => {
  assert.equal(batchName("Show S02E(26,37)", 11), "Show S02E37");
  assert.equal(batchName("Show S02E(26,37)", 12), undefined);
  assert.equal(batchName("Show (5,5)", 0), "Show 05");
  assert.equal(batchName("Show", 40), "Show"); // no counter: never runs out
});

test("new text goes in place of, before or after what a box holds", () => {
  assert.equal(combine("Jujutsu Kaisen E48", "Execution", "after"), "Jujutsu Kaisen E48 - Execution");
  assert.equal(combine("Execution", "Jujutsu Kaisen E48", "before"), "Jujutsu Kaisen E48 - Execution");
  assert.equal(combine("Old", "New", "replace"), "New");
  assert.equal(combine("  ", "Execution", "after"), "Execution"); // nothing to join to
});

test("a pattern without a counter is noticed", () => {
  assert.equal(hasCounter("Show"), false);
  assert.equal(hasCounter("Show (2019)"), false);
  assert.equal(hasCounter("Show S01E(1,12)"), true);
});

test("episode numbers are found in common naming styles", () => {
  assert.deepEqual(episodeOf("Show.S02E13.1080p.mkv"), { season: 2, episode: 13 });
  assert.deepEqual(episodeOf("Show s1 e4.mkv"), { season: 1, episode: 4 });
  assert.deepEqual(episodeOf("Show 3x07.mkv"), { season: 3, episode: 7 });
  assert.deepEqual(episodeOf("[Group] Show - 05 [1080p].mkv"), { episode: 5 });
  assert.deepEqual(episodeOf("Show EP12.mkv"), { episode: 12 });
  assert.deepEqual(episodeOf("Show 1080p x265.mkv"), {});
});

import { showGuess } from "../src/lib/rename.ts";

test("a show's name is guessed from the title or the file name", () => {
  assert.equal(showGuess(file("JJK_S01E01.mkv", "Jujutsu Kaisen - S01E01 - Ryomen Sukuna")), "Jujutsu Kaisen");
  assert.equal(showGuess(file("Jujutsu.Kaisen.S02E05.1080p.mkv")), "Jujutsu Kaisen");
  assert.equal(showGuess(file("[Group] Frieren - 07 [1080p].mkv")), "Frieren");
  assert.equal(showGuess(file("Movie Night.mkv")), "Movie Night");
});
