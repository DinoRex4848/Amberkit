# Tracks

The **Tracks** part of a recipe decides which audio and subtitle tracks go into each output besides the picture: in what order, under what names and languages, which ones players pick first, and whether each audio track is copied or converted to another format. What the finished files are called, and the titles stored in them, are set in [Metadata](metadata.md).

Open it by clicking its card. Its switch turns it off: then every track is copied from the source as it is, with its own name, language and flags, whatever is set in the editor. The editor says so at the top, and the check before Start warns when unchecked or changed tracks would be ignored.

## Layouts

Files whose audio and subtitle tracks match (the same kinds, languages, formats and names, in the same order) share a **layout**, and are arranged together. A season usually has one layout, with the creditless opening and ending, which often have fewer tracks, in a second.

Layouts belong to a group: an edit applies to every file of that layout **in the selected file's group**. A file moved into another group that already has files with the same tracks takes their arrangement; a file unlinked into a group of its own keeps the one it had.

## Tracks

The list shows the tracks in the order the outputs will have them, in three sections: **Audio**, **Subtitles**, and **Fonts, chapters & cover art**. Tracks move within their own section. Each section's heading says how many of its tracks are kept, and **Uncheck all** leaves out every track of that section at once. A section with more than five tracks shows five and scrolls inside its own box: its heading says *Scroll for all*, the next track peeks out at the bottom, a scrollbar is always shown, and a shadow marks the edge with more beyond it. For each track:

| Column | What it does |
| --- | --- |
| Move | Drag the grip, or use the arrows, to move a track among the others of its kind. Audio always comes before subtitles. |
| Keep | Uncheck to leave the track out. Fonts, Chapters, and Cover art have separate checkboxes. |
| Track | Which track of the source it is (Audio 2 is the source's second audio track), and its format. |
| Language | The language stored in the output. Pick one from the list, or type to jump to it: a name (`ger` for German) or a code (`jpn`). The list holds the languages in `data/languages.toml`, and the file's own code when it is not listed. |
| Name | The track's name in the output, which players show in their track menus. Empty leaves it without one. |
| Default | The track players pick first. One per kind, or none: checking one unchecks the others. A track's other flags in the source (commentary, hearing impaired, original language) are kept. |
| Forced | Subtitles a player shows even with subtitles off: signs, songs, lines in another language. |
| Format | Audio: **Copy** keeps the track as it is; **Opus**, **AAC** or **FLAC** converts it. See [Converting audio](#converting-audio). |
| Bitrate | Audio converted to Opus or AAC: **Medium**, **High** or **Max**, each with the bitrate it gives this track. FLAC shows *Lossless* and the bit depth it keeps. |
| Advanced | Audio: swaps Format and Bitrate for a box where you type the track's own FFmpeg arguments. |

Default and Forced are grayed out on a track that is not kept, since it will not be in the output.

**Where files start.** Until you arrange a layout yourself, its files start from the rules in Settings > Tracks (below). With the rules as they come, that is every track kept, in the source's order, with its own names and languages; the **first audio** track and the **first full subtitle** track are Default and the others are not, and nothing is Forced, whatever the source says (sources often mark several tracks default). **Reset** goes back to where the rules start the files.

## Cover art and chapters

When a source contains embedded pictures, **Cover art** starts checked. Leave it checked to copy all supported pictures into an MKV, including thumbnails. Uncheck it to leave them out without affecting fonts or chapters. Files with different numbers of pictures have separate layouts.

Amberkit warns before writing an MP4 with cover art selected or leaving out a picture it cannot copy. **Video only** leaves out all three items.

The [preview](interface.md) always shows the source’s chapter markers, even when you uncheck **Chapters** for the output.

## Converting audio

Every audio track is copied as it is until you choose a **Format** for it, or until *Audio conversion* in Settings > Defaults starts tracks with one:

| Setting | What it does |
| --- | --- |
| Audio conversion | The format audio tracks start with: **Copy** (as it comes), **Opus**, **AAC** or **FLAC**. A track already in that format starts as Copy, and FLAC starts only lossless audio (TrueHD, DTS-HD MA, PCM, ALAC) converted: lossy audio would only grow. |
| Audio bitrate | The preset Opus and AAC start with: **Medium**, **High** (as it comes) or **Max**. The bitrate follows each track's channels, as in the table below. |

Like the rules in Settings > Tracks, these change nothing you have set by hand: layouts you edited keep their choices, and Reset brings one back to these settings.

When a track has a format, the job converts that track, and only that one: the others are still copied. Converting audio does not touch the picture, so with Encode off the job stays a remux (it takes a little longer while the sound is converted).

| Format | Bitrate | Notes |
| --- | --- | --- |
| Opus | Medium, High, Max | The most efficient of the three. Always 48 kHz (other sample rates are converted). |
| AAC | Medium, High, Max | Plays almost everywhere, MP4 included. FFmpeg's own AAC encoder. |
| FLAC | Lossless | Keeps every bit of the source's sound. |

**Bitrates follow the channels.** A preset is a bitrate for each channel layout, and the list shows the one this track gets:

| Preset | Opus 2.0 | Opus 5.1 | Opus 7.1 | AAC 2.0 | AAC 5.1 | AAC 7.1 |
| --- | --- | --- | --- | --- | --- | --- |
| Medium | 192k | 384k | 512k | 192k | 384k | 512k |
| High | 320k | 640k | 896k | 256k | 512k | 640k |
| Max | 512k | 1536k | 2048k | 320k | 640k | 768k |

Opus's *Max* is the most libopus allows, 256 kbit/s for each channel. Mono has its own row, and other layouts (quad, 6.1) scale from the nearest one below, within that limit. The presets live in `data/audio.toml`, a data file like the encoders: a format is added, or a bitrate changed, there.

**Bit depth follows the source.** FLAC from 16-bit audio is 16-bit, and from 24-bit audio (TrueHD or DTS-HD MA from a Blu-ray, 24-bit FLAC or PCM) 24-bit. Opus and AAC have no bit depth of their own: they are made from the source's full depth. Lossy audio (AC-3, AAC, DTS) converted to FLAC is kept in 24 bits, which keeps everything the decoder gives, but it cannot bring back what the lossy format left out, so the file only grows.

**5.1 marked "side".** Many Blu-rays mark their 5.1 as *5.1 (side)*, which libopus refuses; a track like that is given the plain 5.1 layout on its way to Opus, with each channel kept.

**Advanced.** Turn on a track's **Advanced** switch to type its FFmpeg arguments instead, such as `-c:a libopus -b:a 256k -vbr on`. It starts from what Format and Bitrate would write, and a track turned back keeps what you typed for next time. Write the options for audio (`-c:a`, `-b:a`) or with no stream at all (`-b`), never with a track number: Amberkit adds the number for this track, since the list already says which track is which. Allowed: the codec, bitrate, sample rate (`-ar`), channels (`-ac`), `-sample_fmt`, `-af` audio filters, and the encoders' own settings (Opus: `-vbr`, `-application`, `-frame_duration`; AAC: `-aac_coder`, `-profile`; FLAC: `-compression_level`). Anything else (another stream, `-map`, inputs, outputs, files) is refused, with the reason shown under the box as you type, and stops the job until it is fixed. A FLAC conversion without `-sample_fmt` still keeps the source's bit depth, and Opus without `-af` still gets the plain 5.1 layout.

**MP4.** MP4 cannot hold TrueHD, DTS-HD or PCM, so those tracks are left out of an MP4 output, with a warning; converted to Opus, AAC or FLAC, they are kept.

**What else follows.** The recipe's Tracks card counts the converted tracks (*2 audio converted*). With Tracks switched off, conversions are not used, like everything else set there, and the check before Start says so. A file with a converted track cannot be edited in place. Changing a conversion after an output is made remuxes the tracks around the existing picture; see [Existing outputs](../how-it-works/existing-outputs.md).

## Settings > Tracks: where files start

These rules arrange a file's tracks before you touch them. They change nothing you have arranged by hand: changing a rule moves the files still where their layout started, and leaves layouts you edited alone (Reset brings one back to the rules). As they come, the rules keep everything (rule 12: the app is general-purpose); set your own preferences here.

| Setting | What it does |
| --- | --- |
| Preferred audio languages | Language codes in order of preference, separated by commas, such as `jpn, eng`. Audio in other languages starts unchecked, and the rest comes in this order. Empty keeps every language. Tracks whose language is unknown (`und`) are always kept, since the file does not say. |
| Fold away other audio languages | Off as it comes. On, audio in languages not in *Preferred audio languages* is folded under a **Show N more in other languages** row at the bottom of the Audio list, while it is unchecked; click the row to show it, and again to fold it. A track you check stays in view, and audio of an unknown language is never folded, so nothing going into the output is out of sight. Does nothing while *Preferred audio languages* is empty. |
| Preferred subtitle languages | The same for subtitles, such as `eng`. Within a language, full subtitles come before signs and songs. |
| Fold away other subtitle languages | The same for subtitles, with *Preferred subtitle languages*: a file with twenty subtitle languages shows only yours, with the rest a click away. |
| Audio tracks to keep per language | **All of them**; **the best one of each channel layout** (a stereo and a 5.1 track of one language are both kept); or **the best one**. The best copy is the lossless one (TrueHD, FLAC, PCM), else the better format (DTS, E-AC-3, AC-3, Opus, AAC, MP3, in that order); for *the best one*, more channels win a tie. |
| Leave out commentary tracks | Audio marked as commentary in the file, or with "commentary" in its name, starts unchecked. |
| Default subtitle track | **The first one kept** (full dialogue before signs and songs), or **none**, so players start with subtitles off. The first audio track kept is always the default one. |
| Mark signs and songs subtitles as forced | Subtitles that look like signs and songs only are marked Forced, so they show even with subtitles off. |
| Track naming style | **Keep the source's names**, or name each track by its language (*Japanese*, *English (Signs & Songs)*), language and channels (*Japanese 2.0*), or language and format (*Japanese · FLAC 2.0*). |

**Signs and songs** subtitles are told apart by name (signs, songs or forced in the track's name) or by size: a track with a quarter of the lines of the largest track in its language, or fewer, is taken to be signs and songs only. The line counts come from the statistics most Matroska files carry; without them, only the name counts (and when they were left over from a longer file the track was cut from, they are ignored).

The editor leaves excluded tracks unchecked. To include a track, check its box again. Each job keeps the track settings it had when you pressed **Start**, even if you change the rules later. Files of one layout all start from the arrangement its first file gets, and a file added later (or found by a refresh) takes the arrangement of the files already in its layout and group.

Preferred languages take three-letter codes (`jpn`) or the two-letter ones (`ja`), separated by commas, spaces or any other punctuation (`(jpn, eng)` works too). Audio of an unknown language is always kept, even with *the best one*, since unknown tracks may be different languages.

The recipe's **Tracks** card says how many tracks are left out, or *Arranged* when tracks are only moved, renamed or flagged, and how many audio tracks are converted. The output is checked after the job: it must have exactly the tracks kept.

Each file's arrangement is kept in the project file (see [Projects](../how-it-works/recipes.md#project-files)).

## Changing a finished file

Changing tracks (or, in Metadata, names and titles) after an output is made does not make its picture again: Start renames the file, edits its names in place, or remuxes its tracks around the existing picture, whichever is lightest. See [Existing outputs and the fingerprint](../how-it-works/existing-outputs.md).
