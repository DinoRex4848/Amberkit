import type { Theme, Values } from "./types";

const TEXT_SCALE: Record<string, number> = { small: 0.92, normal: 1, large: 1.1, larger: 1.22 };

/** Applies the Appearance settings: theme tokens, interface size, text size, motion. */
export function applyAppearance(themes: Theme[], values: Values): void {
  const root = document.documentElement;
  const theme = themes.find((t) => t.id === values["appearance.theme"]) ?? themes[0];
  if (theme) {
    for (const [token, value] of Object.entries(theme.tokens)) {
      root.style.setProperty(`--${token}`, value);
    }
    root.dataset.theme = theme.id;
  }
  const zoom = Number(values["appearance.interface_size"] ?? 100) / 100 || 1;
  root.style.setProperty("zoom", String(zoom));
  root.style.setProperty("--ui-zoom", String(zoom));
  root.style.setProperty("--text-scale", String(TEXT_SCALE[String(values["appearance.text_size"])] ?? 1));
  root.dataset.reducedMotion = values["appearance.reduced_motion"] ? "true" : "false";
}

/** CSS zoom on the root scales layout; fixed-position maths must undo it. */
export function uiZoom(): number {
  return Number(getComputedStyle(document.documentElement).getPropertyValue("--ui-zoom")) || 1;
}
