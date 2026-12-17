# Design language

How Amberkit looks, as tokens and rules. The code that applies it lives in `frontend/src/styles/`.

## Character

Dark and low-contrast, with neutral grays. One bright accent, used sparingly: the primary action, the active tab, selection, sliders and focus rings. Small, spaced-out capital labels sit above sections. Dense but calm, with thin 1px borders, small radii, and most text between 9 and 13px.

## Color

Every color in the app is a named token, and a theme is one file giving a value for each ([how to make one](guides/themes.md)). Components never use a raw color; they use `var(--token)`. The only exception is the placeholder video frame, which is content rather than interface.

| Token | Role | Amber | Dino |
| --- | --- | --- | --- |
| `bg` | Page background | `#161616` | `#161918` |
| `panel` | Top bar, left panel, bottom panel | `#1e1e1e` | `#202421` |
| `panel-2` | Right panel | `#212121` | `#222722` |
| `stage` | Behind the preview | `#111111` | `#171c18` |
| `raised` | Cards, layers, menus | `#282828` | `#262e26` |
| `input` | Input background | `#181818` | `#181c19` |
| `line` | Borders, dividers | `#333333` | `#363d37` |
| `line-2` | Input and hover borders | `#454545` | `#434d43` |
| `text` | Main text | `#f0eee9` | `#eeeedd` |
| `label` | Field labels | `#d2d0cb` | `#cbd3c5` |
| `muted` | Secondary text, section labels | `#a09e99` | `#9baba0` |
| `dim` | Help text, placeholders | `#7a7873` | `#84947f` |
| `accent` | Primary action, selection | `#f0b24a` | `#d1ec89` |
| `accent-hover` | Primary action on hover | `#f7c76f` | `#e0f9a5` |
| `on-accent` | Text on the accent | `#2b1d06` | `#20281b` |
| `ok` | Success | `#a8cc8f` | `#9fc8a5` |
| `danger` | Errors | `#ef958a` | `#ee9a8d` |
| `warn` | Warnings | `#e98f5c` | `#e8c17b` |
| `kind-video` / `kind-encode` / `kind-tracks` | Dots marking recipe parts and job kinds | `#8fb8de` / `#b9a0e0` / `#7fcfc0` | `#90b9dc` / `#bb9bde` / `#7ad7bd` |
| `shade` | Shadows and the dim layer behind dialogs (optional token) | `#000000` | `#000000` |

**Derived shades** are mixed in CSS from the tokens, so themes do not have to supply them: `--accent-soft` (selected rows and cards), `--accent-line` (selected borders), and the tinted message backgrounds `--ok-soft`, `--warn-soft`, `--danger-soft`, `--info-soft`. Selected text is solid `accent` with `on-accent` text, so it stands out in a box.

**Amber surfaces are neutral gray.** In the Amber theme only the accent and, slightly, the text carry warmth. Warm-tinted backgrounds read as maroon.

**Warnings vs the accent.** Warnings are usually amber, which is Amber's accent. So warnings use a distinct orange and always carry an icon and a left border, and are never confused with a selected or primary element.

**Message boxes** have a tinted background with a 2px left border in the status color (`.msg .msg-info|ok|warn|danger`).

## Type

- **Inter** (variable), bundled with the app through `@fontsource-variable/inter`, so Linux and Windows match.
- Base 13px. Field labels 11–12px. Help text 10px with 1.6 line height.
- Titles: brand 19px weight 800; Settings category title 21px weight 500; bar title 15px weight 500.
- Section labels: 10px, weight 600, letter-spacing 1.6px, `muted`, in capitals (`.eyebrow`). Smaller group labels: 9px, letter-spacing 1.5px (`.eyebrow-sm`).
- Tags (such as `HDR`): 9px, letter-spacing 1px, 1px border, radius 3 (`.tag`).
- Numbers use tabular figures (`.num`).

Font sizes are tokens (`--fs-9` … `--fs-21`) multiplied by `--text-scale`, which is how Settings > Appearance > Text size works. Interface size uses CSS `zoom` on the root, so layout code that does pointer or position math divides by `uiZoom()`.

## Shape and spacing

- Radii: 3 tags, 4 inputs, 5 buttons, 7 cards, 10 logo mark and dialogs (`--r-*`).
- Top bar 76px. Tab strip 43px. Panel padding 12 to 22px.
- Spacing scale: 4 / 8 / 12 / 16 / 24 (`--s-1` … `--s-5`).

## Controls

| Control | Look | Class / component |
| --- | --- | --- |
| Button | 1px border, padding 8×12, radius 5. Hover lightens background and border. | `.btn` |
| Primary button | Accent background, dark text, weight 700. One per screen: Start. | `.btn.primary` |
| Ghost button | Transparent background, same border. Top bar and toolbars. | `.btn.ghost` |
| Input | `input` background, 1px border, radius 4. | `.input` |
| Drop-down | Drawn by Amberkit, not the system, so it matches on Windows and Linux. Keyboard: arrows, Enter, Esc. | `<Select>` |
| Switch | Small pill, accent when on. Turns recipe parts and layers on and off. | `<Switch>` |
| Checkbox | 14px square, accent when checked. Includes sources in a run. | `<Checkbox>` |
| Slider | Thin track with an accent fill and handle. The value shows at the right of the label. | `<Slider>` |
| Segmented | Joined buttons; the chosen one has an accent border and tint. | `<Segmented>` |
| Focus | 2px accent outline, 3px offset (drawn inside tall tabs). Shown only while moving around with the keyboard: a navigation key (Tab, arrows, Home/End, Page Up/Down) turns rings on, any click turns them off. Other keys never do, so a clicked button does not light up when you type. | `:focus-visible`, `lib/modality.ts` |
| Tabs | Text buttons 24px apart. The active one is accent with a 2px underline, and can show a count badge. | `.tabs .tab` |
| Layer card | `raised`, 1px border, radius 7, drag grip, title, one-line summary, switch. Opens in place to show settings. Reorders by dragging its header strip: vertical only, kept inside its list, 55% opacity while dragged, with a 2px accent drop line where it will land. Controls inside the open card (sliders) never start a drag. | `.card` |
| Dialog | Radius 10, deep shadow, dimmed and blurred backdrop. | `.overlay .dialog` |
| Right-click menu | `raised` panel, radius 6, a small capital heading naming what was clicked, icons, shortcut hints on the right, separators. Danger items in `danger`. Opens with right-click, the Menu key or Shift+F10. | `useMenu().openMenu()` |
| Library item | A tile (icon, name, description, tag) in grid view, or one row with the same parts in list view. New and Import actions sit above the groups. An accent line shows the drop position. | `.lib-item` |
| Not wired | Dashed gray tag with a plug icon. Marks controls whose feature has not arrived yet. | `.unwired` |

Icons come from [Lucide](https://lucide.dev) (`lucide-react`), not Unicode symbols, which render differently on each system.

## Logo

A rounded square in the accent color holding a heavy dark lowercase "a." It is followed by the name AMBER at weight 800 with 2px letter-spacing, and a small muted KIT beneath. The mark follows the theme's accent color.

## Layout

- A top bar across the full width: logo, sections (Work, Library), Open folder, Settings, and the one primary Start button.
- Below it, Sources, a flexible center, and Recipe share the width. Automatic widths range from 210–290px for Sources and 292–390px for Recipe. Dragging the dividers can widen Sources to 560px and Recipe to 520px. The layout reserves 480px for the editor and queue whenever the window can fit all three minimum widths.
- A magnifying glass in the warning color appears between the checkbox and filename for a trimmed source. It stays visible when the filename is shortened.
- Center column: a bar, the editor for whatever is selected in the recipe (preview for video layers, the encode form, tracks, output), then the bottom panel. The bottom panel has Queue, Log and Report tabs. It can be dragged taller or shorter, and can collapse to its tab strip.
- Right column: heading with the recipe selector, a scrolling body with the four recipe parts in their fixed order, and a fixed footer for engine status.
- Settings is a large panel over the main window: categories on the left, a search box on top, and each category resettable on its own. It opens on General, then remembers the last category until Amberkit is closed. Lists that can grow, such as color themes, go at the bottom of their page so they never push other settings out of view.
- Library keeps Recipes, VS Filters, Encoder profiles and Models in separate tabs. Each tab has collapsible headings with counts, a grip for reordering groups, and a toggle for tiles or rows. Themes live only in Settings.
