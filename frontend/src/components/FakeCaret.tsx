import { useLayoutEffect, useState } from "react";

let canvas: HTMLCanvasElement | null = null;

/** How wide ``text`` is in ``input``'s font. */
function textWidth(input: HTMLInputElement, text: string): number {
  canvas ??= document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  if (!ctx) return 0;
  const cs = getComputedStyle(input);
  ctx.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
  return ctx.measureText(text).width;
}

/**
 * A blinking text cursor (or, with ``from``, a shaded selection from there to ``index``) drawn over a box at character ``index`` of ``value``: typing into several boxes at
 * once shows where each one's cursor is. All of them are drawn (the real one is hidden meanwhile), so they
 * blink together; giving them a new ``key`` on every change restarts the blink, keeping them solid while
 * the cursors move, as a real cursor does.
 */
export function FakeCaret({ input, value, index, from }: { input: HTMLInputElement | null; value: string; index: number; from?: number }) {
  const [box, setBox] = useState<{ left: number; right: number; top: number; height: number } | null>(null);
  const anchor = from ?? index;
  useLayoutEffect(() => {
    if (!input) return;
    const cs = getComputedStyle(input);
    const pad = parseFloat(cs.paddingLeft) + parseFloat(cs.borderLeftWidth);
    const inner = input.offsetLeft + pad;
    const limit = input.offsetLeft + input.offsetWidth - parseFloat(cs.paddingRight);
    const at = (n: number) => Math.max(inner, Math.min(inner + textWidth(input, value.slice(0, n)) - input.scrollLeft, limit));
    const [a, b] = [Math.min(index, anchor), Math.max(index, anchor)];
    const inset = Math.max(4, input.offsetHeight * 0.22);
    setBox({ left: at(a), right: at(b), top: input.offsetTop + inset, height: input.offsetHeight - inset * 2 });
  }, [input, value, index, anchor]);
  if (!box) return null;
  // Selected text is shaded, as a real selection is, and has no cursor of its own.
  if (anchor !== index)
    return <span className="fake-selection" style={{ left: box.left, width: box.right - box.left, top: box.top, height: box.height }} aria-hidden="true" />;
  return <span className="fake-caret" style={{ left: box.left, top: box.top, height: box.height }} aria-hidden="true" />;
}
