// Run with `npm test`. The same presets as tests/test_audio.py, so the window shows what the job does.
import assert from "node:assert/strict";
import { test } from "node:test";
import { bitrate, flacDepth, simpleText } from "../src/lib/audio.ts";

const opus = {
  id: "opus", label: "Opus", ffmpeg: "libopus", lossless: false, max_per_channel: 256,
  bitrates: {
    "1": { medium: 96, high: 160, max: 256 },
    "2": { medium: 192, high: 320, max: 512 },
    "6": { medium: 384, high: 640, max: 1536 },
    "8": { medium: 512, high: 896, max: 2048 },
  },
};
const flac = { id: "flac", label: "FLAC", ffmpeg: "flac", lossless: true, bitrates: {} };
const formats = { presets: [], formats: [opus, flac] };

test("presets follow the channels", () => {
  assert.deepEqual(["medium", "high", "max"].map((q) => bitrate(opus, q, 2)), [192, 320, 512]);
  assert.equal(bitrate(opus, "max", 6), 1536);
  assert.equal(bitrate(opus, "high", 3), 480);
  assert.equal(bitrate(opus, "max", 4), 1024);
});

test("simple choices as advanced arguments", () => {
  assert.equal(simpleText(formats, { format: "opus", quality: "high" }, 6), "-c:a libopus -b:a 640k");
  assert.equal(simpleText(formats, { format: "flac", quality: "high" }, 6), "-c:a flac");
  assert.equal(flacDepth(16), 16);
  assert.equal(flacDepth(24), 24);
  assert.equal(flacDepth(0), 24);
});
