import type { Shortcut } from "./types";

const KEY_NAMES: Record<string, string> = {
  " ": "Space",
  ArrowUp: "Up",
  ArrowDown: "Down",
  ArrowLeft: "Left",
  ArrowRight: "Right",
  Escape: "Esc",
};

/** "Ctrl+Shift+Z" style name for a key event, matching shortcuts.toml. */
export function eventKeys(e: KeyboardEvent): string {
  const parts: string[] = [];
  if (e.ctrlKey || e.metaKey) parts.push("Ctrl");
  if (e.altKey) parts.push("Alt");
  if (e.shiftKey) parts.push("Shift");
  let key = KEY_NAMES[e.key] ?? e.key;
  if (key.length === 1) key = key.toUpperCase();
  if (!["Control", "Shift", "Alt", "Meta"].includes(key)) parts.push(key);
  return parts.join("+");
}

export function normalise(keys: string): string {
  const parts = keys.split("+").map((p) => (p.length === 1 ? p.toUpperCase() : p));
  const mods = ["Ctrl", "Alt", "Shift"].filter((m) => parts.includes(m));
  const rest = parts.filter((p) => !mods.includes(p));
  return [...mods, ...rest].join("+");
}

export function findShortcut(e: KeyboardEvent, shortcuts: Shortcut[]): Shortcut | undefined {
  const pressed = eventKeys(e);
  return shortcuts.find((s) => normalise(s.keys) === pressed);
}

export function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

/** Not typing text: a slider, switch, checkbox or the like has no undo of its own. */
const NO_TEXT = new Set(["range", "checkbox", "radio", "button", "submit", "reset", "color", "file", "image"]);

/** A box with text in it, where Ctrl+Z and Ctrl+Shift+Z undo the typing. A slider is not one. */
export function isTextEntry(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target instanceof HTMLInputElement) return !NO_TEXT.has(target.type);
  return target.isContentEditable || target.tagName === "TEXTAREA";
}

/** A focused control that handles plain keys itself (Space, arrows). Source rows are not. */
export function isControl(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.tagName === "BUTTON") return true;
  const role = target.getAttribute("role");
  return role !== null && ["switch", "checkbox", "slider", "radio", "tab", "menuitem", "separator"].includes(role);
}
