# Tracks and names

The **Tracks & names** part of a recipe decides what goes into each output besides the picture: which audio and subtitle tracks, in what order, under what names and languages, which ones players pick first, and what the finished files are called. It comes before Encode in the recipe because it chooses the tracks.

Open it by clicking either row of its card (**Audio & subtitles** or **Episode names**). Each row has its own switch: with a row off, what is set there is not used, and the check before Start says so.

## Layouts

Files whose audio and subtitle tracks match (the same kinds, languages, formats and names, in the same order) share a **layout**, and are arranged together. A season usually has one layout, with the creditless opening and ending, which often have fewer tracks, in a second.

Layouts belong to a group: an edit applies to every file of that layout **in the selected file's group**. A file moved into another group that already has files with the same tracks takes their arrangement; a file unlinked into a group of its own keeps the one it had.

## Tracks

The list shows the tracks in the order the outputs will have them. For each:

| Column | What it does |
| --- | --- |
| Move | Drag the grip, or use the arrows, to move a track among the others of its kind. Audio always comes before subtitles. |
| Keep | Untick to leave the track out. Fonts (the attachments styled subtitles use) and Chapters can be left out too. |
| Track | Which track of the source it is (Audio 2 is the source's second audio track), and its format. |
| Language | The language stored in the output. Pick one from the list; it holds the languages in `data/languages.toml`, and the file's own code when it is not listed. |
| Name | The track's name in the output, which players show in their track menus. Empty leaves it without one. |
| Default | The track players pick first. One per kind, or none: ticking one unticks the others. |
| Forced | Subtitles a player shows even with subtitles off: signs, songs, lines in another language. |

**Reset** goes back to the source's tracks: all kept, in their own order, with their own names, languages and flags.

The recipe's **Audio & subtitles** row says how many tracks are left out, or *Arranged* when tracks are only moved, renamed or flagged. The output is checked after the job: it must have exactly the tracks kept.

Each file's arrangement is kept in the project file (see [Projects](../how-it-works/recipes.md#project-files)).

## Episode names

See [The window: Tracks & names](interface.md#tracks--names) for the output name and title boxes, typing into several at once, and linking names and titles.
