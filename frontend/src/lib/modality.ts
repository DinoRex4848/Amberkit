/**
 * Show focus rings only to people moving around with the keyboard.
 *
 * Chromium shows :focus-visible on a clicked button as soon as any key is
 * pressed, even one that does nothing (such as "1"), which looks like a stray
 * highlight. Instead, Amberkit marks the page as being used with the keyboard
 * only after a navigation key, and with the pointer again on any click.
 */
const NAVIGATION_KEYS = new Set([
  "Tab",
  "ArrowUp",
  "ArrowDown",
  "ArrowLeft",
  "ArrowRight",
  "Home",
  "End",
  "PageUp",
  "PageDown",
  "F6",
]);

export function trackInputModality(): void {
  const root = document.documentElement;
  root.dataset.input = "pointer";
  window.addEventListener(
    "keydown",
    (e) => {
      if (NAVIGATION_KEYS.has(e.key)) root.dataset.input = "keyboard";
    },
    true,
  );
  window.addEventListener("pointerdown", () => (root.dataset.input = "pointer"), true);
}
