# Metadata

The **Metadata** part of a recipe decides what the finished files are called and the title stored inside each one. It comes after Encode, just before Output. The tracks inside a file (which ones, their names, languages and flags) are set in [Tracks](tracks.md).

Each file has an **output name** (the finished file's name, without `.mkv`) and a **title** (stored inside the file, shown by players). An empty box keeps the source's. Open the editor by clicking the Metadata card; it lists the ticked files of the selected file's group, one row each. See [The window: Metadata](interface.md#metadata) for typing into several boxes at once and linking names and titles.

Its switch turns it off: then every output keeps the source's name (or Settings > Defaults > Output naming pattern) and title, whatever is typed in the editor. The editor says so at the top, and the check before Start warns when typed names or titles would be ignored.

The recipe's **Metadata** card says how many files are renamed, or *Unchanged*.

## Renaming many episodes at once

**Rename…** above the list (or Shift+F2 in the list) opens the rename bar. It renames the selected episodes, or all of them when none is selected, in list order. While it is open, the boxes show in amber what each file would get; nothing changes until you press Enter (or the **Rename** button). Esc closes it. Ctrl+Z undoes a rename like any other edit.

The list holds all the group's ticked files, creditless openings and endings too. To number only the episodes, select them first (click the first file name and Shift+click the last).

**Names** or **Titles** chooses which boxes it fills. With names and titles linked, it fills both.

**Pattern** gives every file a name built from a pattern:

| In the pattern | Becomes |
| --- | --- |
| `#`, `##`, `###` … | A number counting up from **Start at**, one per episode, padded with zeros to the run's length: `##` gives 01, 02 … 10, 11; `###` gives 001. |
| `{name}` | The source's file name, without its extension. |
| `{title}` | The title typed or looked up for the file, else the source's title. |
| `{season}`, `{episode}` | The season and episode numbers in the source's file name (`S01E05`, `1x05`, `E05`, ` - 05`), padded to two digits. `{episode:3}` pads to three. Empty when the name has none. |
| `\#` | A plain `#`. |

Anything else is kept as typed. Some examples, for three selected files:

| Pattern | Start at | Gives |
| --- | --- | --- |
| `Jujutsu Kaisen S02E##` | 1 | Jujutsu Kaisen S02E01, S02E02, S02E03 |
| `Jujutsu Kaisen S02E##` | 25 | Jujutsu Kaisen S02E25, S02E26, S02E27 |
| `Show S{season}E{episode}` | | the numbers already in each file's name |
| `{name} (Remastered)` | | each source name with " (Remastered)" added |

**List** takes a pasted list instead, one line per episode: the first line goes to the first episode, and so on. Handy for a list of episode titles copied from a website. Lines left over are ignored, and episodes with no line keep theirs.

**Look up titles…** above the list (also a tab of the rename bar) fetches the episodes' titles from TVMaze or TMDB (turn one on in Settings > Metadata first; until then the button says so). It fills the titles (and, with names and titles linked, the names too):

1. Type the show's name (it starts with a guess from the first file's title or name) and press Enter or **Search**.
2. Pick the show from the list, with its first year to tell remakes apart.
3. Choose how files are matched to episodes: **by the episode numbers in the names** (the output name typed for a file, else its source name: `S02E05`, `2x05`, ` - 05`; **Season** is used for names without one), or **in list order**, the first file being episode **From episode** of **Season**.

The boxes show each title found in amber; files with no match keep theirs. Enter (or **Rename**) applies. To name the files after the titles too, apply the titles first, then rename names with a pattern such as `Jujutsu Kaisen S02E## - {title}` (`{title}` is the title typed or looked up, else the source's).

Names are made safe for file names (characters Windows does not allow are left out). If two files would get the same name, the bar says so; Start refuses outputs that would overwrite each other.

## Settings > Metadata

| Setting | What it does |
| --- | --- |
| Title lookup service | **Off** (as it comes), **TVMaze** or **TMDB**: where *Look up titles* in the rename bar gets episode titles. Nothing is sent anywhere until you choose one, and then only the show's name you type. |
| TMDB key | TMDB needs a free key of your own: an API key or a read access token from themoviedb.org (your account's Settings > API). Paste it and press Save; it is kept in a file of its own beside the settings (`keys.toml`, readable only by you), never in the settings file, and never shown again. **Forget** removes it. |

## Changing a finished file

Changing names or titles after an output is made does not make its picture again: Start renames the file or edits its title in place, whichever is lightest. See [Existing outputs and the fingerprint](../how-it-works/existing-outputs.md).
