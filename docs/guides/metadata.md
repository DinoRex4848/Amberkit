# Metadata

The **Metadata** part of a recipe decides what the finished files are called and the title stored inside each one. It comes after Encode, just before Output. The tracks inside a file (which ones, their names, languages and flags) are set in [Tracks](tracks.md).

Each file has an **output name** (the finished file's name, without `.mkv`) and a **title** (stored inside the file, shown by players). An empty box keeps the source's. Open the editor by clicking the Metadata card; it lists the checked files of the selected file's group, one row each. See [The window: Metadata](interface.md#metadata) for typing into several boxes at once and linking names and titles.

Its switch turns it off: then every output keeps the source's name (or Settings > Defaults > Output naming pattern) and title, whatever is typed in the editor. The editor says so at the top, and the check before Start warns when typed names or titles would be ignored.

The recipe's **Metadata** card says how many files are renamed, or *Unchanged*.

## Batch rename

**Batch rename** above the list (or Shift+F2 in the list) adds a row under the column names, with a pattern box for the output names and one for the titles, and a checkbox on every episode. **Apply** and **Cancel** sit in that row, above the checkboxes. Type a pattern with a counter, and the boxes below show in amber what each checked episode would get. **Apply** (or Enter) sets them, just as if you had typed them; **Cancel** (or Esc) closes the row and changes nothing. Ctrl+Z undoes it like any other edit.

A counter has two numbers in parentheses, written as `(start,end)`. It counts up by one for each checked episode, in list order, starting from the first checked one:

| Pattern | Gives |
| --- | --- |
| `Attack on Titan S01E(1,25)` | Attack on Titan S01E01, S01E02 … S01E25 |
| `Attack on Titan S02E(26,37)` | Attack on Titan S02E26, S02E27 … S02E37 |
| `Show E(1,120)` | Show E001, E002 … (padded to as many digits as the end has, at least two) |

- **Fewer episodes than the range:** the counting just stops early.
- **More checked episodes than the range:** the ones after the end are left as they are.
- **Parentheses without a comma** are kept as typed, so `Show (2019) S01E(1,12)` gives `Show (2019) S01E01`.

Uncheck episodes to leave them out, such as creditless openings and endings: the counting skips them. When several episodes are selected as you open Batch rename, only those start checked.

**Replace / Before / After** (under the help in the batch row) decides where the new text goes:
- **Replace:** in place of what each box holds.
- **Before** or **After:** in front of it or behind it, joined by ` - `. For an empty box, this is what it shows grayed out (the source's name or title).

It applies to both pattern boxes, so leave the name box empty if you only want to add to the titles.

An empty pattern box leaves that column alone. With names and titles linked, a pattern typed in only one box fills both. If two episodes would get the same name, the row says so; Start refuses outputs that would overwrite each other.

## Fetch titles

**Fetch titles…** above the list fetches the episodes' titles from TVMaze or TMDB, in a popup of its own. Turn one on in Settings > Metadata first; until then the button says so.

1. Type the show's name (it starts with a guess from the first file's title or name) and press Enter or **Search**.
2. Pick the show from the list, with its first year to tell remakes apart.
   - **Episode order** (TMDB): TMDB lists some shows, many long anime among them, as one long season. Jujutsu Kaisen, for example, is a single 59-episode "Season 1" there. The seasons as broadcast are kept in **episode groups** that TMDB users make, such as a group called "Seasons".
   - This list offers TMDB's own seasons and every group the show has. When your files need a season TMDB's own list doesn't have, Amberkit starts from a group that has it, preferring one named after seasons and with the most episodes.
   - A group's parts count as seasons: "Season 3: Part 1" is season 3, and "Specials" is season 0.
3. Choose how files are matched to episodes:
   - **By episode numbers in the names:** uses the output name typed for a file, else its source name (`S02E05`, `2x05`, ` - 05`). **Season** is used for names without one.
   - **In list order:** the first checked file is episode **From episode** of **Season**.

**Put each title found** has the same Replace / Before / After choice: in place of the file's title, or before or after it, joined by ` - `. The popup lists the files with the title each would get. Uncheck files to leave them out. **Set titles** fills the titles of the files that got one, and the names too when names and titles are linked. Files with no match keep theirs. The popup remembers the show you searched for while Amberkit is open.

## Numbers and titles together

Batch rename and Fetch titles build on each other through Before and After, in either order. For example, to get titles like `Jujutsu Kaisen E48 - Execution`:

- **Number first:** batch rename the titles with `Jujutsu Kaisen E(48,59)` (Replace). Then fetch titles with **After**.
- **Fetch first:** fetch titles (Replace). Then batch rename the titles with `Jujutsu Kaisen E(48,59)` and **Before**.

With names and titles linked, the names follow.

Names are made safe for file names (characters Windows does not allow are left out).

## Settings > Metadata

| Setting | What it does |
| --- | --- |
| Title lookup service | **Off** (as it comes), **TVMaze** or **TMDB**: where **Fetch titles…** gets episode titles. Nothing is sent anywhere until you choose one, and then only the show's name you type. |
| TMDB key | TMDB needs a free key of your own: an API key or a read access token from themoviedb.org (your account's Settings > API). Paste it and press Save; it is kept in a file of its own beside the settings (`keys.toml`, readable only by you), never in the settings file, and never shown again. **Forget** removes it. |

## Changing a finished file

Changing names or titles after an output is made does not make its picture again: Start renames the file or edits its title in place, whichever is lightest. See [Existing outputs and the fingerprint](../how-it-works/existing-outputs.md).
