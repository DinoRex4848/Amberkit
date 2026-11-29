// Run with `npm test` (Node's own test runner; Node 22.18 or newer reads TypeScript as it is).
import assert from "node:assert/strict";
import { test } from "node:test";
import { episodeOf, expand, varies } from "../src/lib/rename.ts";

const file = (name: string, title = "") => ({ name, title });

test("a run of # counts up, padded to its length", () => {
  const names = ["a.mkv", "b.mkv", "c.mkv"].map((n, i) => expand("Jujutsu Kaisen S02E##", file(n), i));
  assert.deepEqual(names, ["Jujutsu Kaisen S02E01", "Jujutsu Kaisen S02E02", "Jujutsu Kaisen S02E03"]);
  assert.equal(expand("Ep ###", file("x.mkv"), 4, 13), "Ep 017");
  assert.equal(expand("#", file("x.mkv"), 120), "121"); // wider than the run: not cut
  assert.equal(expand("Part \\# #", file("x.mkv"), 0), "Part # 1");
});

test("placeholders come from the source", () => {
  const f = file("JJK_S01E05.mkv", "Ryomen Sukuna");
  assert.equal(expand("{name} - {title}", f, 0), "JJK_S01E05 - Ryomen Sukuna");
  assert.equal(expand("Show S{season}E{episode}", f, 0), "Show S01E05");
  assert.equal(expand("E{episode:3}", f, 0), "E005");
  assert.equal(expand("{nope} {", f, 0), "{nope} {"); // not a placeholder: kept as typed
  assert.equal(expand("S{season}", file("Movie.mkv"), 0), "S");
});

test("episode numbers are found in common naming styles", () => {
  assert.deepEqual(episodeOf("Show.S02E13.1080p.mkv"), { season: 2, episode: 13 });
  assert.deepEqual(episodeOf("Show s1 e4.mkv"), { season: 1, episode: 4 });
  assert.deepEqual(episodeOf("Show 3x07.mkv"), { season: 3, episode: 7 });
  assert.deepEqual(episodeOf("[Group] Show - 05 [1080p].mkv"), { episode: 5 });
  assert.deepEqual(episodeOf("Show EP12.mkv"), { episode: 12 });
  assert.deepEqual(episodeOf("Show 1080p x265.mkv"), {});
});

test("a pattern that gives every file the same name is noticed", () => {
  assert.equal(varies("Show"), false);
  assert.equal(varies("Show \\#"), false);
  assert.equal(varies("Show ##"), true);
  assert.equal(varies("{name} v2"), true);
});

import { showGuess } from "../src/lib/rename.ts";

test("a show's name is guessed from the title or the file name", () => {
  assert.equal(showGuess(file("JJK_S01E01.mkv", "Jujutsu Kaisen - S01E01 - Ryomen Sukuna")), "Jujutsu Kaisen");
  assert.equal(showGuess(file("Jujutsu.Kaisen.S02E05.1080p.mkv")), "Jujutsu Kaisen");
  assert.equal(showGuess(file("[Group] Frieren - 07 [1080p].mkv")), "Frieren");
  assert.equal(showGuess(file("Movie Night.mkv")), "Movie Night");
});
