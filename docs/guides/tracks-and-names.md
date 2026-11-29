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
| Default | The track players pick first. One per kind, or none: ticking one unticks the others. A track's other flags in the source (commentary, hearing impaired, original language) are kept. |
| Forced | Subtitles a player shows even with subtitles off: signs, songs, lines in another language. |

Default and Forced are greyed out on a track that is not kept, since it will not be in the output.

**Where files start.** Until you arrange a layout yourself, its files start from the rules in Settings > Tracks & names (below). With the rules as they come, that is every track kept, in the source's order, with its own names and languages; the **first audio** track and the **first full subtitle** track are Default and the others are not, and nothing is Forced, whatever the source says (sources often mark several tracks default). **Reset** goes back to where the rules start the files.

## Settings > Tracks & names: where files start

These rules arrange a file's tracks before you touch them. They change nothing you have arranged by hand: changing a rule moves the files still where their layout started, and leaves layouts you edited alone (Reset brings one back to the rules). As they come, the rules keep everything (rule 12: the app is general-purpose); set your own preferences here.

| Setting | What it does |
| --- | --- |
| Preferred audio languages | Language codes in order of preference, separated by commas, such as `jpn, eng`. Audio in other languages starts unticked, and the rest comes in this order. Empty keeps every language. Tracks whose language is unknown (`und`) are always kept, since the file does not say. |
| Preferred subtitle languages | The same for subtitles, such as `eng`. Within a language, full subtitles come before signs and songs. |
| Audio tracks to keep per language | **All of them**; **the best one of each channel layout** (a stereo and a 5.1 track of one language are both kept); or **the best one**. The best copy is the lossless one (TrueHD, FLAC, PCM), else the better format (DTS, E-AC-3, AC-3, Opus, AAC, MP3, in that order); for *the best one*, more channels win a tie. |
| Leave out commentary tracks | Audio marked as commentary in the file, or with "commentary" in its name, starts unticked. |
| Default subtitle track | **The first one kept** (full dialogue before signs and songs), or **none**, so players start with subtitles off. The first audio track kept is always the default one. |
| Mark signs and songs subtitles as forced | Subtitles that look like signs and songs only are marked Forced, so they show even with subtitles off. |
| Track naming style | **Keep the source's names**, or name each track by its language (*Japanese*, *English (Signs & Songs)*), language and channels (*Japanese 2.0*), or language and format (*Japanese · FLAC 2.0*). |
| Title lookup service | **Off** (as it comes), **TVMaze** or **TMDB**: where *Look up titles* in the rename bar gets episode titles. Nothing is sent anywhere until you choose one, and then only the show's name you type. |
| TMDB key | TMDB needs a free key of your own: an API key or a read access token from themoviedb.org (your account's Settings > API). Paste it and press Save; it is kept in a file of its own beside the settings (`keys.toml`, readable only by you), never in the settings file, and never shown again. **Forget** removes it. |

**Signs and songs** subtitles are told apart by name (signs, songs or forced in the track's name) or by size: a track with a quarter of the lines of the largest track in its language, or fewer, is taken to be signs and songs only. The line counts come from the statistics most Matroska files carry; without them, only the name counts.

Tracks the rules leave out are unticked in the editor, so you can see them and tick them back. A job takes the arrangement the editor showed when Start was pressed: changing a rule afterwards does not change jobs already in the queue. Files of one layout all start from the arrangement its first file gets, and a file added later (or found by a refresh) takes the arrangement of the files already in its layout and group.

Preferred languages take three-letter codes (`jpn`) or the two-letter ones (`ja`). Audio of an unknown language is always kept, even with *the best one*, since unknown tracks may be different languages.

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

**Look up titles…** in an Episodes header (also a tab of the rename bar) fetches the episodes' titles from TVMaze or TMDB (turn one on in Settings > Tracks & names first; until then the button says so). It fills the titles (and, with names and titles linked, the names too):

1. Type the show's name (it starts with a guess from the first file's title or name) and press Enter or **Search**.
2. Pick the show from the list, with its first year to tell remakes apart.
3. Choose how files are matched to episodes: **by the episode numbers in the names** (the output name typed for a file, else its source name: `S02E05`, `2x05`, ` - 05`; **Season** is used for names without one), or **in list order**, the first file being episode **From episode** of **Season**.

The boxes show each title found in amber; files with no match keep theirs. Enter (or **Rename**) applies. To name the files after the titles too, apply the titles first, then rename names with a pattern such as `Jujutsu Kaisen S02E## - {title}` (`{title}` is the title typed or looked up, else the source's).

Names are made safe for file names (characters Windows does not allow are left out). If two files would get the same name, the bar says so; Start refuses outputs that would overwrite each other.

## Changing a finished file

Changing names, titles or tracks after an output is made does not make its picture again: Start renames the file, edits its names in place, or remuxes its tracks around the existing picture, whichever is lightest. See [Existing outputs and the fingerprint](../how-it-works/existing-outputs.md).
