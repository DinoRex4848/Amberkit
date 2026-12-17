import assert from "node:assert/strict";
import { test } from "node:test";
import { panelLayout } from "../src/lib/panels.ts";

test("side panels follow the window until each is resized", () => {
  const initial = panelLayout(1480, {});
  assert.equal(initial.sources.width, 222);
  assert.equal(initial.recipe.width, 311);
  const wide = panelLayout(2200, { sources: 425 });
  assert.equal(wide.sources.width, 425);
  assert.equal(wide.recipe.width, 390);
  assert.equal(panelLayout(2200, { sources: undefined }).sources.width, 290);
});

test("each drag limit accounts for the other panel and the center", () => {
  const panels = panelLayout(1400, { sources: 410, recipe: 450 });
  assert.equal(panels.sources.max, 1400 - 480 - 450);
  assert.equal(panels.recipe.max, 1400 - 480 - 410);
  const wide = panelLayout(2400, { sources: 9999, recipe: 9999 });
  assert.equal(wide.sources.width, 560);
  assert.equal(wide.recipe.width, 520);
});

test("narrow windows share space without losing the preferred widths", () => {
  const preferred = { sources: 550, recipe: 500 };
  for (const width of [667, 982, 1000, 1251, 1480, 1560, 1920]) {
    const { sources, recipe } = panelLayout(width, preferred);
    for (const panel of [sources, recipe]) {
      assert.ok(panel.min <= panel.width && panel.width <= panel.max);
    }
    assert.ok(width - sources.width - recipe.width >= Math.min(480, width - 210 - 292));
  }
  const restored = panelLayout(1920, preferred);
  assert.equal(restored.sources.width, 550);
  assert.equal(restored.recipe.width, 500);
});
