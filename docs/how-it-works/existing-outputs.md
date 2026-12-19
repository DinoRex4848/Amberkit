# Existing outputs and the fingerprint

An upscale can take hours. Changing an episode's name, title or tracks afterward should take seconds, and never make the picture again. To make that possible, every output Amberkit writes carries a small **fingerprint**, and Start looks at outputs made before to decide the lightest way to the new one (rule 4).

## The fingerprint

Two tags are stored in each output (Matroska global tags; MP4 metadata):

| Tag | A hash of |
| --- | --- |
| `AMBERKIT_VIDEO` | Everything that makes the picture: the source's video itself (a hash of two stretches of its video packets, at the start and the middle, so another episode of the same length, or a different release, is never taken for it, while editing the source's names or flags changes nothing), the active video layers and their settings (filters, scripts, Recover Detail, and each model by its file, so new weights under the same name count as a change), the encoder's arguments (Keep HDR included), the model precision, and the trim. |
| `AMBERKIT_TRACKS` | Which of the source's tracks the output carries, in what order, how each converted audio track is converted, the embedded pictures kept, and its container. |

Names, titles, languages and the default and forced flags are not in the fingerprint: Amberkit reads them from the output itself and compares. Nothing in the tags says anything about you or your files beyond those hashes.

## What Start does with an output made before

Start looks at the outputs made before for each file: where the file's **last output** went (the project file remembers it, so an output that is to get a new name is still found), and whatever is at the place the job will write. Of the two, the one needing less work is kept. If the new name is another file (an output kept beside it with **Keep both**, or a name another episode has), the kept output stays where it is, under its own name, rather than replace that file; the log says so. Then:

| What changed | What Amberkit does | Time |
| --- | --- | --- |
| Nothing | Skips the file: it is up to date. The log says so. | None |
| Only the output name | Renames the file. | Instant |
| Only the title, track names, languages or default and forced flags | Edits the output **in place** with MKVToolNix (`mkvpropedit`). The picture and tracks are not touched. | Seconds |
| The tracks (one left out, moved, or added back from the source) | A remux takes the video from the existing output and the tracks from the source, checks the new file, and replaces the old one. (When the recipe copies the video anyway, Encode off, it simply remuxes the source again.) | About as long as copying the file |
| The picture (layers, encoder, trim), or the output has no fingerprint | The whole job runs. Start asks first what to do with the existing output (skip, replace, or keep both), as before. | The whole job |

When the check before Start opens (for another question, such as a warning), it lists the outputs whose picture is kept and what will happen to each; the log always says what was done. **Show command** (in the Encode editor) shows the command that will run instead: the `mkvpropedit` edit, the remux, or a note that nothing needs to. Outputs made before milestone 4 have no fingerprint, so they are made again the first time.

**Run again** (in the queue) always runs the whole job and replaces the output: the way to remake an output that is up to date, for example after a VS filter's file was edited outside Amberkit.

**In place** is the one time Amberkit changes a file without writing a new one (rule 9): only the output's own header is rewritten, and only when you asked for new names. Only what differs is set, so a track whose language is already right keeps its own tags (a region or script, such as `zh-Hans`). Afterward the output is checked again: its names and flags must be the ones asked for. Without MKVToolNix, or for MP4 outputs, Amberkit remuxes instead, which still keeps the picture. Settings > Tools & runtime > **MKVToolNix** chooses which copy is used.

**Keeping the picture** needs the source too, when tracks change: the audio, subtitles, fonts, chapters, and cover art always come from the source, so they can be added back as well as left out. A trimmed output keeps its trim: the source's tracks are cut to match it.

Track flags other than Default and Forced (commentary, hearing impaired, original language) are carried from the source as they are.

If an output made before changes between Start and its turn in the queue (for example, a different picture), the job notices and makes the whole output, following your answer about existing outputs.

## Where the last output is remembered

The project file keeps each file's last output under `output`, relative to the project's folder (see [Project files](recipes.md#project-files)). An output on another drive than the project (Windows) is not remembered, since saved paths are never absolute (rule 10); Start then only finds outputs at the place the job writes.

## Editing the files themselves

Output > **Edit the files in place** changes the files you opened instead of writing new ones: their title, and their tracks' names, languages and Default and Forced flags, as set in Tracks and Metadata. The starter recipe **Fix names and metadata** has it on. It takes seconds per file, whatever its size.

This is the one exception to "sources are never modified" (rule 9), so it is only done when asked for, and the check before Start says which files will change (Settings > Prompts > *Files are to be edited in place* can stop asking). There is no copy to go back to.

Only what can be changed without writing a new file is allowed: MKV files, with the video layers and Encode off, every track kept in its place, no trim, and no output name (a file edited in place keeps its name). Anything else is refused before Start, saying why; turn the switch off to write new files instead. It needs MKVToolNix. After the edit the file is read again: its names and flags must be the ones asked for. Settings > Defaults > *Keep the source's modified time* keeps the file's own time.

## Moving a kept output

A rename to another folder creates the folder. To another disk, the file is copied beside its new name as `.moving`, renamed into place once complete, and only then is the old one removed, so a full disk or an unplugged drive never leaves half a file under the new name.
