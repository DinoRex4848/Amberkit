# Adding a colour theme

Every colour in Amberkit comes from a theme. A theme is one small text file, so making your own needs no code.

## Pick a theme

Settings > Appearance > Colour scheme, at the bottom of the page. The change applies at once and is remembered.

Amberkit ships two themes:

- **Amber**, the default: amber gold on neutral dark greys.
- **Dino**: green on green-tinted greys.

## Make your own

1. In **Settings > Appearance**, pick the theme closest to what you want and press **New theme**. Amberkit copies it into your themes folder as a new file (for example `amber-copy.toml`) and switches to it. **Open themes folder** shows you where it went.

   | System | Usual location |
   | --- | --- |
   | Linux | `~/.local/share/Amberkit/themes` |
   | Windows | `%APPDATA%\Amberkit\themes` |

2. Open the new file in any text editor. Change the `name`, the `description` and the colours. [`amber.toml`](../../src/amberkit/data/themes/amber.toml) explains what each colour is for.
3. Close and reopen Settings. Amberkit reads the themes folder again each time Settings opens, so your changes show without a restart. Your themes are marked "yours".

You can also make a theme file by hand: copy any theme into the folder and give it a new `id` (lowercase letters, digits and dashes).

```toml
[theme]
id = "midnight"
name = "Midnight"
description = "Cool blue accent on near-black."

[tokens]
bg = "#101114"
panel = "#17181c"
# … every token must be present
accent = "#6aa8ff"
```

A theme file with the same `id` as a shipped theme replaces it.

## The tokens

Every token must be given except `shade`, as `#rgb` or `#rrggbb` (`#rrggbbaa` also works). A file with a missing, unknown or malformed token is skipped, and Amberkit says why when it starts.

| Token | Used for |
| --- | --- |
| `bg` | Page background |
| `panel` | Top bar, left panel, bottom panel |
| `panel-2` | Right panel (recipe) |
| `stage` | Behind the preview |
| `raised` | Cards, recipe layers, menus |
| `input` | Inside text boxes and drop-downs |
| `line` | Borders and dividers |
| `line-2` | Input borders, hover borders |
| `text` | Main text |
| `label` | Field labels |
| `muted` | Secondary text, section labels |
| `dim` | Help text, placeholders |
| `accent` | Primary button, selection, active tab, sliders, focus ring |
| `accent-hover` | Primary button on hover |
| `on-accent` | Text and icons on the accent colour |
| `ok` | Success |
| `danger` | Errors |
| `warn` | Warnings. Keep it distinct from `accent`: warnings also carry an icon and a left border |
| `kind-video` | Marks video layers and video jobs |
| `kind-encode` | Marks the encode part and encode jobs |
| `kind-tracks` | Marks the Tracks and Metadata parts |
| `shade` | Optional, black if left out. Shadows under menus and dialogs, and the dim layer behind dialogs |

A few softer shades, such as the selection background, are mixed from these automatically.

## Tips

- Keep `text` on `bg` readable: aim for a contrast ratio of at least 7:1, and 4.5:1 for `muted`.
- `on-accent` should be dark on a light accent and light on a dark one.
- Surfaces read best when they differ only slightly: `bg` darkest, then `panel`, `panel-2`, `raised`.
