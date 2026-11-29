# Tracks and names

The **Tracks & names** part of a recipe decides what goes into each output besides the picture: which audio and subtitle tracks, in what order, under what names and languages, which ones players pick first, and what the finished files are called. It comes before Encode in the recipe because it chooses the tracks.

Open it by clicking either row of its card (**Audio & subtitles** or **Episode names**). Each row has its own switch: with a row off, what is set there is not used, and the check before Start says so.

## Layouts

Files whose audio and subtitle tracks match (the same kinds, languages, formats and names, in the same order) share a **layout**, and are arranged together. A season usually has one layout, with the creditless opening and ending, which often have fewer tracks, in a second.

Layouts belong to a group: an edit applies to every file of that layout **in the selected file's group**. A file moved into another group that already has files with the same tracks takes their arrangement; a file unlinked into a group of its own keeps the one it had.

## Tracks

The list shows the tracks in the order the outputs will have them, in three sections: **Audio**, **Subtitles**, and **Fonts & chapters**. Tracks move within their own section. For each:

| Column | What it does |
| --- | --- |
| Move | Drag the grip, or use the arrows, to move a track among the others of its kind. Audio always comes before subtitles. |
| Keep | Untick to leave the track out. Fonts (the attachments styled subtitles use) and Chapters can be left out too. |
| Track | Which track of the source it is (Audio 2 is the source's second audio track), and its format. |
| Language | The language stored in the output. Pick one from the list, or type to jump to it: a name (`ger` for German) or a code (`jpn`). The list holds the languages in `data/languages.toml`, and the file's own code when it is not listed. |
| Name | The track's name in the output, which players show in their track menus. Empty leaves it without one. |
| Default | The track players pick first. One per kind, or none: ticking one unticks the others. |
| Forced | Subtitles a player shows even with subtitles off: signs, songs, lines in another language. |

Default and Forced are greyed out on a track that is not kept, since it will not be in the output.

**Where files start.** Every track is kept, in the source's order, with its own names and languages. The **first audio** and the **first subtitle** track are Default and the others are not, and nothing is Forced, whatever the source says (sources often mark several tracks default). **Reset** goes back to this.

The recipe's **Audio & subtitles** row says how many tracks are left out, or *Arranged* when tracks are only moved, renamed or flagged. The output is checked after the job: it must have exactly the tracks kept.

Each file's arrangement is kept in the project file (see [Projects](../how-it-works/recipes.md#project-files)).

## Episode names

Each file has an **output name** (the finished file's name, without `.mkv`) and a **title** (stored inside the file, shown by players). An empty box keeps the source's. See [The window: Tracks & names](interface.md#tracks--names) for typing into several boxes at once and linking names and titles.

### Renaming many episodes at once

**Rename…** in an Episodes header (or Shift+F2 in the list) opens the rename bar. It renames the selected episodes, or all of them when none is selected, in list order. While it is open, the boxes show in amber what each file would get; nothing changes until you press Enter (or the **Rename** button). Esc closes it. Ctrl+Z undoes a rename like any other edit.

**Names** or **Titles** chooses which boxes it fills. With names and titles linked, it fills both.

**Pattern** gives every file a name built from a pattern:

| In the pattern | Becomes |
| --- | --- |
| `#`, `##`, `###` … | A number counting up from **Start at**, one per episode, padded with zeros to the run's length: `##` gives 01, 02 … 10, 11; `###` gives 001. |
| `{name}` | The source's file name, without its extension. |
| `{title}` | The source's title. |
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

Names are made safe for file names (characters Windows does not allow are left out). If two files would get the same name, the bar says so; Start refuses outputs that would overwrite each other.
