/**
 * Follow one pointer drag until the button is released or the system cancels
 * it (a touch turned into a scroll, the window lost the pointer, and so on).
 *
 * `onEnd` gets `true` for a normal release and `false` for a cancel. While the
 * drag lasts, `bodyClass` (if given) is set on <body>, for cursors and for
 * turning off text selection. Returns a function that ends the drag early, as
 * a cancel.
 */
export function trackPointer(
  onMove: (e: PointerEvent) => void,
  onEnd?: (released: boolean) => void,
  bodyClass?: string,
): () => void {
  let done = false;
  const finish = (released: boolean) => {
    if (done) return;
    done = true;
    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("pointerup", up);
    window.removeEventListener("pointercancel", cancel);
    window.removeEventListener("blur", cancel);
    if (bodyClass) document.body.classList.remove(bodyClass);
    onEnd?.(released);
  };
  const up = () => finish(true);
  const cancel = () => finish(false);
  if (bodyClass) document.body.classList.add(bodyClass);
  window.addEventListener("pointermove", onMove);
  window.addEventListener("pointerup", up);
  window.addEventListener("pointercancel", cancel);
  window.addEventListener("blur", cancel);
  return cancel;
}
