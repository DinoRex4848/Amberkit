# Recipes, profiles and project files

A **recipe** says what happens to a file: its video layers, how it is encoded, which tracks are kept and how outputs are named, and where they go. Every file in a project, or in one of its groups, shares one recipe. Recipes, encoder profiles and VS filters are plain files (rule 6): making one is saving a file, and sharing one is copying it.

## Where they live

| Kind | Built in (read-only) | Your own |
| --- | --- | --- |
| Recipes | inside Amberkit, `data/recipes` | `recipes` in Amberkit's data folder |
| Encoder profiles | inside Amberkit, `data/profiles` | `profiles` in Amberkit's data folder |

Amberkit's data folder is `~/.local/share/Amberkit` on Linux and `%APPDATA%\Amberkit` on Windows. The Library's right-click menu and the recipe save button's menu open these folders.

Built-in files are never changed. Saving a changed built-in recipe asks for a name and saves your own copy. Your own recipe saves over itself with **Ctrl+S**.

## The recipe in use

The recipe panel's list shows the recipe the selected file's group uses. Picking another one replaces it; if the one in use has changes that are not saved, Amberkit asks first. When the recipe in use has been changed since it was loaded, the list says **(changed)** and the save button shows a dot.

A project keeps its own copy of its recipe (in the project file, below). Editing or deleting a saved recipe later does not change projects that used it.

The save button: click to save (Ctrl+S), right-click for **Save as a new recipe**, **Import a recipe file** and **Open recipes folder**.

## Encoder profiles

A profile is a saved Encode part: encoder, quality, speed, bit depth and tune, or Advanced arguments. In the Encode editor, **Load a profile** copies one into the recipe, and **Save as profile** saves the current settings. The recipe keeps its own copy, so changing the profile later does not change it.

## Recipe file format

TOML, one recipe per file. Only choices are saved; titles, help texts and summaries are filled in by Amberkit when the file is read.

```toml
format = 1
name = "My season"
description = "Upscale, encode, keep the chosen tracks."

[video]
enabled = true

[[video.layers]]
type = "model"
model = "plksr-mini-v2"        # a model id; "" means "pick one when used"

[[video.layers]]
type = "recover"
values = { amount = 20 }

[encode]
enabled = true
mode = "simple"                # or "advanced", with: advanced = "-c:v libx265 -crf 18"
simple = { encoder = "av1", rate = "quality", quality = 20, preset = "6", depth = 10 }

[tracks]
enabled = true

[output]
container = "MKV"
folder = ""                    # "" writes beside the source, in a folder called Amberkit
```

A built-in file may also have `order`, its place in the list. A profile file holds `name`, `description` and an `[encode]` table like the one above.

## Project files

Opening a folder makes it a project. Its choices are saved a moment after each change, in `amberkit-project.json`:

- its groups and each group's recipe (with a note of which saved recipe it came from);
- for each file, by its file name: its group, whether it is ticked, the output name and title typed in Tracks & names, and its unticked tracks.

Opening the folder again, or refreshing it (F5), brings all of this back. Files added since get the defaults; files that are gone are ignored. Opening a folder writes nothing until you change something.

Settings > Storage > **Project files** chooses where the file goes:

- **Beside the videos** (default): it travels with the folder.
- **In Amberkit's data folder**: under `projects`, so the video folder is never written to. Use this for read-only or shared folders.
- **Do not save projects**: every open starts from the recipe for new projects.

If the file cannot be written (a read-only folder), Amberkit says so once and keeps working.

The recipe a folder starts with the first time is Settings > Defaults > **Recipe for new projects**, which lists your own recipes too. Loose files (added rather than opened as a folder) are not saved.
