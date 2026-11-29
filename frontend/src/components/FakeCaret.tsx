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
 * A blinking text cursor drawn over a box at character ``index`` of ``value``: typing into several boxes at
 * once shows where each one's cursor is. All of them are drawn (the real one is hidden meanwhile), so they
 * blink together; giving them a new ``key`` on every change restarts the blink, keeping them solid while
 * the cursors move, as a real cursor does.
 */
export function FakeCaret({ input, value, index }: { input: HTMLInputElement | null; value: string; index: number }) {
  const [box, setBox] = useState<{ left: number; top: number; height: number } | null>(null);
  useLayoutEffect(() => {
    if (!input) return;
    const cs = getComputedStyle(input);
    const pad = parseFloat(cs.paddingLeft) + parseFloat(cs.borderLeftWidth);
    const x = input.offsetLeft + pad + textWidth(input, value.slice(0, index)) - input.scrollLeft;
    const inset = Math.max(4, input.offsetHeight * 0.22);
    setBox({ left: Math.min(x, input.offsetLeft + input.offsetWidth - 2), top: input.offsetTop + inset, height: input.offsetHeight - inset * 2 });
  }, [input, value, index]);
  if (!box) return null;
  return <span className="fake-caret" style={{ left: box.left, top: box.top, height: box.height }} aria-hidden="true" />;
}
