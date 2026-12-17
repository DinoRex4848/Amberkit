import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { uiZoom } from "./appearance";

export type MenuItem =
  | { label: string; icon?: ReactNode; keys?: string; onSelect: () => void; disabled?: boolean; danger?: boolean }
  | { separator: true }
  | { heading: string };

interface MenuState {
  x: number;
  y: number;
  items: MenuItem[];
}

interface MenuApi {
  /** Open a right-click menu at the pointer (or at the element, for the keyboard). */
  openMenu: (e: React.MouseEvent | React.KeyboardEvent, items: MenuItem[]) => void;
}

const MenuContext = createContext<MenuApi | null>(null);

function isAction(item: MenuItem): item is Extract<MenuItem, { onSelect: () => void }> {
  return "onSelect" in item;
}

export function MenuProvider({ children }: { children: ReactNode }) {
  const [menu, setMenu] = useState<MenuState | null>(null);
  const [active, setActive] = useState(-1);
  const [shift, setShift] = useState({ x: 0, y: 0 });
  const ref = useRef<HTMLDivElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);

  const close = useCallback(() => {
    setMenu(null);
    returnFocus.current?.focus?.();
  }, []);

  const openMenu = useCallback((e: React.MouseEvent | React.KeyboardEvent, items: MenuItem[]) => {
    e.preventDefault();
    e.stopPropagation();
    const z = uiZoom();
    let x: number, y: number;
    if ("clientX" in e && (e.clientX || e.clientY)) {
      x = e.clientX;
      y = e.clientY;
    } else {
      const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
      x = r.left + 12;
      y = r.bottom - 4;
    }
    returnFocus.current = document.activeElement as HTMLElement | null;
    setShift({ x: 0, y: 0 });
    setActive(-1);
    setMenu({ x: x / z, y: y / z, items });
  }, []);

  // Keep the menu on screen.
  useLayoutEffect(() => {
    if (!menu || !ref.current) return;
    const z = uiZoom();
    const r = ref.current.getBoundingClientRect();
    const dx = Math.min(0, window.innerWidth - 8 - r.right) / z;
    // A long queue menu can have too little space on either side of the pointer.
    const dy = r.bottom > window.innerHeight - 8 ? Math.max(8 - r.top, -r.height) / z : 0;
    setShift({ x: dx, y: dy });
    ref.current.focus();
  }, [menu]);

  useEffect(() => {
    if (!menu) return;
    const onDown = (e: Event) => {
      if (e.target instanceof Node && ref.current?.contains(e.target)) return;
      setMenu(null);
    };
    const onBlur = () => setMenu(null);
    document.addEventListener("mousedown", onDown, true);
    document.addEventListener("scroll", onBlur, true);
    window.addEventListener("resize", onBlur);
    window.addEventListener("blur", onBlur);
    return () => {
      document.removeEventListener("mousedown", onDown, true);
      document.removeEventListener("scroll", onBlur, true);
      window.removeEventListener("resize", onBlur);
      window.removeEventListener("blur", onBlur);
    };
  }, [menu]);

  const actions = menu ? menu.items.map((it, i) => (isAction(it) && !it.disabled ? i : -1)).filter((i) => i >= 0) : [];

  const onKey = (e: React.KeyboardEvent) => {
    if (!menu) return;
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      close();
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const pos = actions.indexOf(active);
      const next = e.key === "ArrowDown" ? (pos + 1) % actions.length : (pos - 1 + actions.length) % actions.length;
      setActive(actions[next] ?? -1);
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      const item = menu.items[active];
      if (item && isAction(item) && !item.disabled) {
        close();
        item.onSelect();
      }
    }
  };

  const value = useMemo(() => ({ openMenu }), [openMenu]);

  return (
    <MenuContext.Provider value={value}>
      {children}
      {menu &&
        createPortal(
          <div
            ref={ref}
            className="ctx-menu"
            role="menu"
            tabIndex={-1}
            style={{ left: menu.x + shift.x, top: menu.y + shift.y }}
            onKeyDown={onKey}
            onContextMenu={(e) => e.preventDefault()}
          >
            {menu.items.map((item, i) => {
              if ("separator" in item) return <div key={i} className="ctx-sep" role="separator" />;
              if ("heading" in item) return <div key={i} className="ctx-heading">{item.heading}</div>;
              return (
                <div
                  key={i}
                  role="menuitem"
                  aria-disabled={item.disabled}
                  className={`ctx-item${i === active ? " active" : ""}${item.disabled ? " disabled" : ""}${item.danger ? " danger" : ""}`}
                  onPointerMove={() => !item.disabled && i !== active && setActive(i)}
                  onPointerLeave={() => setActive(-1)}
                  onClick={() => {
                    if (item.disabled) return;
                    close();
                    item.onSelect();
                  }}
                >
                  <span className="ctx-icon">{item.icon}</span>
                  <span className="ctx-label">{item.label}</span>
                  {item.keys && <span className="ctx-keys">{item.keys}</span>}
                </div>
              );
            })}
          </div>,
          document.body,
        )}
    </MenuContext.Provider>
  );
}

export function useMenu(): MenuApi {
  const ctx = useContext(MenuContext);
  if (!ctx) throw new Error("useMenu outside MenuProvider");
  return ctx;
}

/** Opens a menu from the keyboard: the Menu key or Shift+F10, as on Windows and Linux desktops. */
export function isMenuKey(e: React.KeyboardEvent): boolean {
  return e.key === "ContextMenu" || (e.shiftKey && e.key === "F10");
}
