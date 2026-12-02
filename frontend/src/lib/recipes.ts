import type { Layer, Recipe, RecipeEntry } from "./types";

/** What a recipe's user chose, without the texts Amberkit fills in. A saved Model layer with no model
 *  matches any model: a starter recipe gets one filled in when it is loaded. */
function choices(r: Recipe, saved?: Recipe) {
  const layer = (l: Layer, i: number) => ({
    type: l.type,
    enabled: l.enabled,
    model: l.type === "model" && saved && !saved.video.layers[i]?.model ? "" : (l.model ?? ""),
    filter: (l as Layer & { filter?: string }).filter ?? "",
    code: (l as Layer & { code?: string }).code ?? "",
    values: l.settings.map((s) => s.value),
  });
  return JSON.stringify({
    video: { enabled: r.video.enabled, layers: r.video.layers.map(layer) },
    encode: { enabled: r.encode.enabled, mode: r.encode.mode, simple: r.encode.simple, advanced: r.encode.mode === "advanced" ? r.encode.advanced : "" },
    tracks: { enabled: r.tracks.enabled },
    metadata: { enabled: r.metadata.enabled },
    output: r.output,
  });
}

/** The saved recipe this one came from, if it is still there. */
export function savedOf(recipe: Recipe, entries: RecipeEntry[]): RecipeEntry | undefined {
  return entries.find((e) => e.id === recipe.source?.id);
}

/** Whether the recipe has been changed since it was loaded or saved. One that never was saved counts as changed. */
export function isChanged(recipe: Recipe, entries: RecipeEntry[]): boolean {
  const saved = savedOf(recipe, entries)?.recipe;
  return !saved || choices(recipe, saved) !== choices(saved, saved);
}
