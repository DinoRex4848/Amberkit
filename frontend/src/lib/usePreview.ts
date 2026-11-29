import { useEffect, useRef, useState } from "react";
import { api, type ApiError } from "./api";
import type { PreviewFrame, PreviewPicture, Recipe } from "./types";

/** A preview frame ready to draw: its pictures as bitmaps, and what the core said about it. */
export interface ShownFrame {
  meta: Omit<PreviewFrame, "pictures">;
  source?: ImageBitmap;
  result?: ImageBitmap;
  /** The file it belongs to. */
  sourceId: string;
}

/** Recipe edits arrive this long after the last change, so a slider being dragged does not ask for a frame
 *  at every step. Frame changes go at once. */
const RECIPE_SETTLE = 200;

async function toBitmap(p: PreviewPicture): Promise<ImageBitmap> {
  // Three bytes a pixel from the core; the canvas wants four.
  const n = p.width * p.height;
  const rgba = new Uint8ClampedArray(n * 4);
  const src = p.data;
  for (let i = 0, j = 0; i < n * 3; i += 3, j += 4) {
    rgba[j] = src[i];
    rgba[j + 1] = src[i + 1];
    rgba[j + 2] = src[i + 2];
    rgba[j + 3] = 255;
  }
  return createImageBitmap(new ImageData(rgba, p.width, p.height));
}

/**
 * Asks the core for preview frames. One request at a time: while one is on its way, newer wishes (scrubbing,
 * stepping) replace each other, and only the latest is asked for next, so the picture keeps up without a
 * backlog. The last frame stays shown until the next one is ready.
 */
export function usePreview(sourceId: string, frame: number, recipe: Recipe, enabled: boolean, version = 0) {
  const [shown, setShown] = useState<ShownFrame | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const recipeText = JSON.stringify(recipe);
  const [settled, setSettled] = useState(recipeText);
  useEffect(() => {
    if (recipeText === settled) return;
    const t = window.setTimeout(() => setSettled(recipeText), RECIPE_SETTLE);
    return () => window.clearTimeout(t);
  }, [recipeText, settled]);

  // ``version`` changes when the same frame would come out differently (the file has just been indexed).
  const want = useRef({ sourceId, frame, recipe: settled, version });
  want.current = { sourceId, frame, recipe: settled, version };
  const done = useRef("");
  // A wish that arrived just as the last request finished is picked up by running the effect again.
  const [kick, setKick] = useState(0);
  const keyOf = (w: { sourceId: string; frame: number; recipe: string; version: number }) => `${w.sourceId}|${w.frame}|${w.version}|${w.recipe}`;
  const running = useRef(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  useEffect(() => {
    if (!enabled || !sourceId || running.current) return;
    running.current = true;
    setBusy(true);
    void (async () => {
      try {
        for (;;) {
          const w = want.current;
          const key = keyOf(w);
          if (key === done.current || !alive.current) break;
          done.current = key;
          try {
            const got = await api.previewFrame(w.sourceId, w.frame, JSON.parse(w.recipe) as Recipe);
            if (!got || !alive.current) continue;
            const [source, result] = await Promise.all(
              (["source", "result"] as const).map((name) => {
                const pic = got.pictures.find((p) => p.name === name);
                return pic ? toBitmap(pic) : Promise.resolve(undefined);
              }),
            );
            const { pictures: _, ...meta } = got;
            setShown((old) => {
              old?.source?.close();
              if (old?.result !== old?.source) old?.result?.close();
              return { meta, source, result, sourceId: w.sourceId };
            });
            setError("");
          } catch (e) {
            if (alive.current) setError((e as ApiError).message);
          }
        }
      } finally {
        running.current = false;
        if (alive.current) {
          setBusy(false);
          if (keyOf(want.current) !== done.current) setKick((k) => k + 1);
        }
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, sourceId, frame, settled, kick, version]);

  return { shown, error, busy };
}
