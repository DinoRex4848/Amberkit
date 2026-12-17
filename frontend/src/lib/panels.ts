export type Side = "sources" | "recipe";
export type PanelWidths = Partial<Record<Side, number>>;

/** Leave enough space for the editor and queue. At high interface zoom the window
 * can be narrower than all three minimums, so the center gets whatever is left. */
const CENTER_MIN = 480;
const SOURCES_MIN = 210;
const RECIPE_MIN = 292;

export function panelLayout(width: number, preferred: PanelWidths) {
  const room = Math.max(SOURCES_MIN + RECIPE_MIN, Math.floor(width) - CENTER_MIN);
  const sourcesMax = Math.min(560, room - RECIPE_MIN);
  const recipeMax = Math.min(520, room - SOURCES_MIN);
  let sources = Math.max(SOURCES_MIN, Math.min(sourcesMax, preferred.sources ?? Math.min(290, Math.round(width * 0.15))));
  let recipe = Math.max(RECIPE_MIN, Math.min(recipeMax, preferred.recipe ?? Math.min(390, Math.round(width * 0.21))));

  // When the window shrinks, share the space above the minimums. Keep the
  // preferred widths intact so they come back when the window grows again.
  if (sources + recipe > room) {
    const extra = room - SOURCES_MIN - RECIPE_MIN;
    const share = (sources - SOURCES_MIN) / (sources + recipe - SOURCES_MIN - RECIPE_MIN);
    sources = SOURCES_MIN + Math.round(extra * share);
    recipe = room - sources;
  }
  return {
    sources: { width: sources, min: SOURCES_MIN, max: Math.min(sourcesMax, room - recipe) },
    recipe: { width: recipe, min: RECIPE_MIN, max: Math.min(recipeMax, room - sources) },
  };
}
