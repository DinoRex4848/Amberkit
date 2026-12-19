# Recipes, profiles and project files

A **recipe** says what happens to a file: its video layers, how it is encoded, which tracks are kept and how outputs are named, and where they go. Every file in a project, or in one of its groups, shares one recipe. Recipes, encoder profiles and VS filters are plain files (rule 6): making one is saving a file, and sharing one is copying it.

## Where they live

| Kind | Built in (read-only) | Your own |
| --- | --- | --- |
| Recipes | inside Amberkit, `data/recipes` | `recipes` in Amberkit's data folder |
| Encoder profiles | inside Amberkit, `data/profiles` | `profiles` in Amberkit's data folder |

Amberkit's data folder is `~/.local/share/Amberkit` on Linux and `%APPDATA%\Amberkit` on Windows. The Library's right-click menu and the recipe save button's menu open these folders.

Built-in files are never changed. Saving a changed built-in recipe asks for a name and saves your own copy. Your own recipe saves over itself with **Ctrl+S**, also after you renamed it in the Library.

A name can use any letters (日本語のレシピ is fine). Its file name is made from it; two names that would give the same file name (`Shrink!` and `Shrink?`) get files of their own, so one never replaces the other.

A recipe or profile file Amberkit cannot use (made by a newer Amberkit, or edited by hand) is listed in the log and left out; the others still load. An encoder this Amberkit does not know falls back to the default one. Importing such a profile is refused, and nothing is copied.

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

[tracks]
enabled = true                 # false copies every track from the source as it is

[encode]
enabled = true
mode = "simple"                # or "advanced", with: advanced = "-c:v libx265 -crf 18"
simple = { encoder = "av1", rate = "quality", quality = 20, preset = "6", depth = 10 }

[metadata]
enabled = true                 # false keeps the source's output names and titles

[output]
container = "MKV"
folder = ""                    # "" writes beside the source, in a folder called Amberkit
video_only = false             # true leaves out audio, subtitles, fonts, chapters, and cover art
in_place = false               # true edits the files themselves (names and flags only), see Existing outputs
```

`folder` is a full path. In a project file, a folder inside the project's folder is kept relative to it (`folder = "Done"`), so the project still works when the folder is moved or opened on another computer. A full path from another kind of system (`D:\Out` read on Linux) is not guessed at: the job says so and asks for another output folder.

An output never replaces a source: not its own, not another file in the project (naming `ep1` "ep2" beside `ep2.mkv`), and not one a queued job still reads. A job checks again when it starts: if the output folder or naming pattern changed while it waited in the queue, so that it would write somewhere it was not checked for, it stops and asks to be started again.

Recipes saved before Tracks and Metadata were split had one `[tracks]` table with two switches, `items = [{ id = "t1", … }, { id = "t2", … }]` (audio and subtitles, episode names). They are still read: the first becomes Tracks and the second Metadata, and both are off when the old part was.

A built-in file may also have `order`, its place in the list. A profile file holds `name`, `description` and an `[encode]` table like the one above.

## Project files

Opening a folder makes it a project. Its choices are saved a moment after each change, in `amberkit-project.json`:

- its groups and each group's recipe (with a note of which saved recipe it came from);
- for each file, by its file name: its group, whether it is checked, the output name and title typed in Metadata, its trim, and its track arrangement (`tracks`: one entry per track in output order, with `keep`, `name`, `lang`, `default` and `forced`, and for a converted audio track `convert`, such as `{"format": "opus", "quality": "high"}` or `{"format": "opus", "advanced": true, "args": "-c:a libopus -b:a 256k"}`; see [Tracks](../guides/tracks.md)). Fonts (`f`), chapters (`c`), and cover art (`p`) each store only an ID and a `keep` flag. Older projects keep artwork by default. Files saved before milestone 4 listed unchecked tracks as `drop`, which is still read. `output` is where the file's last output went, relative to the folder, so a renamed output keeps its picture (see [Existing outputs](existing-outputs.md)).

Opening the folder again brings all of this back. Refreshing it (F5) keeps the groups and choices in the window as they are, even when project files are off, and keeps files added from other folders. Files added since get the defaults; files that are gone are ignored. Opening a folder writes nothing until you change something, and the last change is saved when you open another folder or close Amberkit.

If the project file cannot be read (damaged, or written by a newer Amberkit), the folder opens with the recipe for new projects and the log says why. The file is left as it is: nothing is saved over it until you move it away.

Settings > Storage > **Project files** chooses where the file goes:

- **Beside the videos** (default): it travels with the folder.
- **In Amberkit's data folder**: under `projects`, so the video folder is never written to. Use this for read-only or shared folders.
- **Do not save projects**: every open starts from the recipe for new projects.

The desktop window waits for the last project save before it closes, even if you just made a change in a large folder. If the save fails, Amberkit stays open and explains why. Fix the problem or change **Settings > Storage > Project files** to **In Amberkit’s data folder**, then close again to retry. Choose **Close without saving** only if you are willing to lose the unsaved changes.

If you use `amberkit serve` in a regular browser, give autosave time to finish before closing the tab. The browser limits how much data a closing tab can send.

The recipe a folder starts with the first time is Settings > Defaults > **Recipe for new projects**, which lists your own recipes too. Loose files (added rather than opened as a folder) are not saved to a file, but adding more keeps the recipe and choices already made.
