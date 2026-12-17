export type LibraryTab = "recipes" | "filters" | "profiles" | "models";

export interface LibraryGroup {
  id: string;
  name: string;
  collapsed: boolean;
  items: string[];
}

export type GroupChange =
  | { action: "create"; name: string; item?: string }
  | { action: "rename"; group: string; name: string }
  | { action: "remove"; group: string }
  | { action: "collapse"; group: string; collapsed: boolean }
  | { action: "move"; group: string; item: string; anchor?: string; after?: boolean }
  | { action: "reorder"; group: string; anchor: string; after: boolean };

export type Drag = { kind: "item" | "group"; id: string };
export type Target = { group: string; item?: string; after: boolean };

/** Group headers accept items at the front, even while folded. A group can only move beside a group. */
export function dropChange(drag: Drag, target: Target): GroupChange | null {
  const { group, item, after } = target;
  if (drag.kind === "group") {
    if (item || group === "ungrouped" || drag.id === group) return null;
    return { action: "reorder", group: drag.id, anchor: group, after };
  }
  if (item === drag.id) return null;
  return { action: "move", group, item: drag.id, anchor: item, after };
}
