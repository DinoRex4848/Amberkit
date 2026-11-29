import { useEffect, useRef, useState } from "react";
import { api, type ApiError } from "./api";
import type { PreviewFrame, PreviewPicture, Recipe } from "./types";

/** A preview frame ready to draw: its pictures as bitmaps, and what the core said about it. */
export interface ShownFrame {
  meta: Omit<PreviewFrame, "pictures">;
  source?: ImageBitmap;
  result?: ImageBitmap;
  /** Preview Encode: the frame after the encoder, once it has been encoded. */
  encoded?: ImageBitmap;
  /** The encoded stretch's bitrate and the size of a whole file at that rate. */
  encodeStats?: { kbps: number; estimate: number };
  /** The file it belongs to. */
  sourceId: string;
}

/** Recipe edits arrive this long after the last change, so a slider being dragged does not ask for a frame
 *  at every step. Frame changes go at once. */
const RECIPE_SETTLE = 200;
/** Preview Encode waits this long on a frame before encoding it, so scrubbing stays quick. */
const ENCODE_SETTLE = 400;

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

const pictureOf = (got: PreviewFrame, name: PreviewPicture["name"]) => {
  const pic = got.pictures.find((p) => p.name === name);
  return pic ? toBitmap(pic) : Promise.resolve(undefined);
};

/**
 * Asks the core for preview frames. One request at a time: while one is on its way, newer wishes (scrubbing,
 * stepping) replace each other, and only the latest is asked for next, so the picture keeps up without a
 * backlog. The last frame stays shown until the next one is ready.
 *
 * With ``encode`` (Preview Encode), each frame comes first as usual, then, once it has been still for a moment,
 * encoded. The encode runs beside the loop, not in it: the next frame asked for goes at once, and the core
 * gives up on the encode (it answers 204), so the slow part never holds up scrubbing.
 */
export function usePreview(sourceId: string, frame: number, recipe: Recipe, enabled: boolean, version = 0, encode = false) {
  const [shown, setShown] = useState<ShownFrame | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [encoding, setEncoding] = useState(false);

  const recipeText = JSON.stringify(recipe);
  const [settled, setSettled] = useState(recipeText);
  useEffect(() => {
    if (recipeText === settled) return;
    const t = window.setTimeout(() => setSettled(recipeText), RECIPE_SETTLE);
    return () => window.clearTimeout(t);
  }, [recipeText, settled]);

  // ``version`` changes when the same frame would come out differently (the file has just been indexed).
  const want = useRef({ sourceId, frame, recipe: settled, version, encode });
  want.current = { sourceId, frame, recipe: settled, version, encode };
  const doneFast = useRef("");
  const doneEncoded = useRef("");
  /** The frame whose Preview Encode is on its way, or "". */
  const encodingKey = useRef("");
  // A wish that arrived just as the last request finished is picked up by running the effect again.
  const [kick, setKick] = useState(0);
  type Wish = typeof want.current;
  const fastKey = (w: Wish) => `${w.sourceId}|${w.frame}|${w.version}|${w.recipe}`;
  const pending = (w: Wish) => fastKey(w) !== doneFast.current || (w.encode && fastKey(w) !== doneEncoded.current);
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
          if (!alive.current) break;
          const w = want.current;
          const key = fastKey(w);
          if (key !== doneFast.current) {
            doneFast.current = key;
            try {
              const got = await api.previewFrame(w.sourceId, w.frame, JSON.parse(w.recipe) as Recipe);
              if (!alive.current) continue;
              if (!got) {
                // Overtaken by someone else's request (another window): ask again, unless we moved on.
                if (fastKey(want.current) === key) {
                  doneFast.current = "";
                  await new Promise((r) => window.setTimeout(r, 150));
                }
                continue;
              }
              const [source, result] = await Promise.all([pictureOf(got, "source"), pictureOf(got, "result")]);
              const { pictures: _, ...meta } = got;
              setShown((old) => {
                for (const b of [old?.source, old?.result, old?.encoded]) b?.close();
                return { meta, source, result, sourceId: w.sourceId };
              });
              setError("");
            } catch (e) {
              if (alive.current) setError((e as ApiError).message);
            }
            continue;
          }
          if (w.encode && key !== doneEncoded.current && encodingKey.current !== key) {
            await new Promise((r) => window.setTimeout(r, ENCODE_SETTLE));
            if (fastKey(want.current) !== key || !want.current.encode) continue; // moved on meanwhile
            doneEncoded.current = key;
            encodingKey.current = key;
            setEncoding(true);
            void (async () => {
              try {
                const got = await api.previewFrame(w.sourceId, w.frame, JSON.parse(w.recipe) as Recipe, true);
                if (!alive.current) return;
                if (!got) {
                  // Given up for a newer frame: coming back to this one encodes it again.
                  if (doneEncoded.current === key) doneEncoded.current = "";
                  return;
                }
                const encoded = await pictureOf(got, "encoded");
                if (fastKey(want.current) !== key) {
                  encoded?.close();
                  return;
                }
                setShown((old) => {
                  old?.encoded?.close();
                  return old && old.sourceId === w.sourceId ? { ...old, encoded, encodeStats: got.encodeStats ?? undefined } : old;
                });
                setError(got.message ? `Preview Encode: ${got.message}` : "");
              } catch (e) {
                if (alive.current) setError(`Preview Encode: ${(e as ApiError).message}`);
              } finally {
                if (encodingKey.current === key) encodingKey.current = "";
                if (alive.current) {
                  setEncoding(encodingKey.current !== "");
                  setKick((k) => k + 1);
                }
              }
            })();
            break;
          }
          break;
        }
      } finally {
        running.current = false;
        if (alive.current) {
          setBusy(false);
          if (pending(want.current)) setKick((k) => k + 1);
        }
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, sourceId, frame, settled, kick, version, encode]);

  return { shown, error, busy, encoding };
}
