import { createContext, useContext } from "react";
import type { Shortcut, Values } from "./types";

const KEY_NAMES: Record<string, string> = {
  " ": "Space",
  ArrowUp: "Up",
  ArrowDown: "Down",
  ArrowLeft: "Left",
  ArrowRight: "Right",
  "+": "Plus",
};

/** Capture and dispatch use the same spelling, including shifted punctuation. */
export function eventKeys(e: KeyboardEvent): string {
  if (e.isComposing || e.getModifierState?.("AltGraph")) return "";
  let key = KEY_NAMES[e.key] ?? e.key;
  if ([...key].length === 1) {
    const upper = key.toUpperCase();
    if ([...upper].length === 1) key = upper;
  } else if (!/^(Space|Plus|Left|Right|Up|Down|Enter|Backspace|Delete|Home|End|PageUp|PageDown|Insert|F([1-9]|1\d|2[0-4]))$/.test(key)) {
    return "";
  }
  const parts: string[] = [];
  if (e.ctrlKey || e.metaKey) parts.push("Ctrl");
  if (e.altKey) parts.push("Alt");
  if (e.shiftKey) parts.push("Shift");
  return [...parts, key].join("+");
}

export function findShortcut(e: KeyboardEvent, shortcuts: Shortcut[]): Shortcut | undefined {
  const pressed = eventKeys(e);
  return pressed ? shortcuts.find((s) => s.keys === pressed) : undefined;
}

export function bindings(defaults: Shortcut[], values: Values) {
  const actions = defaults.map((s) => ({ ...s, keys: String(values[`keyboard.${s.id}`] ?? s.keys) }));
  const keys: Record<string, string> = Object.fromEntries(actions.map((s) => [s.id, s.keys]));
  const hint = (id: string) => keys[id] ? ` (${keys[id]})` : "";
  return { actions, keys, hint };
}

export const ShortcutContext = createContext(bindings([], {}));
export const useShortcuts = () => useContext(ShortcutContext);

/** Editing keys still belong to text fields if assigned to another action. */
export function textEditingKey(e: KeyboardEvent): boolean {
  if (e.altKey && e.ctrlKey) return true; // AltGr on Windows
  if (e.ctrlKey || e.metaKey) return /^(a|c|v|x|y|z|Backspace|Delete|Arrow.+|Home|End|Insert)$/i.test(e.key);
  return e.altKey && /^(Backspace|Arrow.+)$/.test(e.key);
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
