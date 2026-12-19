# Finding your way around

Amberkit's window has two sections along the top: **Work**, where jobs are set up and run, and **Library**, which holds recipes, VS filters, encoder profiles and models. Press **1** for Work and **2** for Library. Settings opens over the window with the gear button or **Ctrl+,**.

Some of what is described here is still being built. Controls whose feature has not arrived yet say "Not wired yet" when you use them.

## Keyboard shortcuts

The keys in this guide are the defaults. Open **Settings > Keyboard** to see your current shortcuts. You can also search Settings by action or key, such as **Rescan** or **Ctrl+O**.

Click a shortcut and press the new key combination. **Esc** cancels recording. If another action uses those keys, **Reassign** moves them to the new action and leaves the previous one unassigned. **Cancel** keeps both as they were. Changes take effect immediately and stay in place when you restart.

Use **×** to clear a shortcut, the circular arrow to restore one default, or **Reset all** to review and restore every default. The gear button always opens Settings, even if you clear its shortcut.

**Export** saves your entire keyboard layout to a TOML file, including unassigned actions. To use it on another machine, choose **Import**, review the changes and click **Apply changes**. Other preferences stay as they are. If a file contains conflicting keys or unknown actions, Amberkit explains the problem and leaves your shortcuts alone.

Focused controls keep their usual keys. For example, **Ctrl+C** copies text in a text box and **F2** renames a focused Library item. **Tab** moves focus and **Shift+F10** opens a context menu. Some combinations, such as **Alt+F4**, are handled by the desktop before Amberkit can see them.

## Work

**Sources** is on the left, the **editor** and queue are in the middle, and **Recipe** is on the right.

Drag either vertical divider to adjust the width of **Sources** or **Recipe**. The dividers stop before the side panels take too much space from the editor. Double-click a divider to restore automatic sizing for that panel. Amberkit remembers your widths while it’s open, including when you switch to Library and back.

You can also Tab to a divider and use **Left** or **Right** to move it. **Home** and **End** set the panel to its minimum and maximum widths. **Enter** restores automatic sizing.

### Selecting sources

Check a file’s box to include it when you press **Start**. Select a row to choose which files an action applies to. Selecting a row leaves the checkbox unchanged.

**Look for the magnifying glass before starting a batch.** It marks a file with a partial **In/Out** range, even when the timeline is zoomed out. Hover over the icon to see which part you’ll keep. To process the whole file, select it, open the preview, and press **Shift+X** or click **×** beside **Out**. The icon disappears when you clear the trim.

| To | Do |
| --- | --- |
| Select one file | Click it |
| Add or remove a file | Ctrl+click |
| Select a run of files | Shift+click the last one, or click and drag down the list |
| Select everything | Ctrl+A in the list |
| Move through the list | Up and Down arrows, with Shift to extend the selection |
| Check or uncheck the selected files | Space, or click a checkbox inside the selection |
| Clear the selection | Click the empty space below the files |

The preview and the recipe follow the file you clicked last.

### Groups

Every file in a project shares one recipe until you **unlink** some of them. Unlinking moves the selected files into a new group whose recipe starts as a copy of the one they left, then changes on its own. Use it for files that need something different: the creditless opening and ending next to the episodes, or a special that needs a crop.

- **Unlink** (below the list, or right-click) makes a new group from the selected files.
- Right-click > **Move to group B** moves files to another group; **Link back to group A** (or the **Link** button) returns them to the first group.
- A group with no files left disappears.
- Once there is a second group, each file shows its group's letter and color, and the recipe panel says which group it is showing. The recipe panel always shows the group of the file you clicked last; editing it changes that group only.
- **Start** processes the checked files in each group with that group’s recipe. Amberkit checks for duplicate output paths across all groups.

Groups and their recipes are kept in the project file. **Remove from project** (right-click, or Delete) takes files out of the project without touching them; the project file remembers it, and adding the file again brings it back.

### Right-click menus

Right-click (or press the Menu key, or Shift+F10) for actions on what is under the pointer:

- **Sources**: check or uncheck files, select all, unlink into a new group, move to a group, link back, remove from the project (Delete). Right-clicking a file outside the selection selects it first.
- **Sources, empty space below the files**: **Refresh files** reads the opened folder again (also F5), picking up files added, renamed or removed since it was opened. Amberkit keeps the recipe, checkbox states, output names, and titles for files still in the folder. Loose files added one by one are not refreshed. **Add files or a folder** and **Select all** are there too.
- **Preview**: copy the current source or result frame (and the encoded frame when Preview Encode is on) to the clipboard as a lossless PNG, ready to paste into an app or straight into a folder.
- **Recipe layers**: edit, turn on or off, move up or down, duplicate, save as a new VS filter, remove.
- **Queue items** let you move a waiting job, open the output folder, show the job's script and commands, show it in the log, cancel it, or remove a finished job from the list.
- **Library items**: open or edit, duplicate, export, delete. Built-in items cannot be deleted; duplicate one to make your own.

### The recipe

The list at the top picks the recipe: the built-in ones and your own. The save button beside it saves the recipe (Ctrl+S); right-click it for **Save as a new recipe**, importing a recipe file, and opening your recipes folder. The list says **(changed)** while the recipe has changes that are not saved. See [Recipes, profiles and project files](../how-it-works/recipes.md).

A recipe has five parts in a fixed order: video layers, tracks, encode, metadata, and output. (Tracks comes before Encode because it chooses the tracks; Encode will later have audio settings for the tracks chosen there.) Each part can be switched off with the switch beside its heading. Clicking a card, or a part's heading, opens its editor in the middle, and the heading of the open part turns amber. To get back to the preview, click the **Video layers** heading, or click the open card or heading again.

- **Video layers** run in the order shown. To reorder, drag a layer by its top strip (the grip and name) up or down. The layer turns see-through and a line shows where it will land; Esc cancels. Alt+Up and Alt+Down will also move the selected layer.
- Click a layer to open its settings in place. **Double-click** to edit it fully: for a VS filter, that opens its script in the editor (see [VS filters](../how-it-works/vs-filters.md)).
- **Add layer** adds a Model, Recover Detail, any VS filter (by category), or a **Custom script** of your own.
- **E** turns the selected layer on or off; **Alt+Up** and **Alt+Down** move it.
- In any drop-down list, typing jumps to an option: the start of its name (`ger` for German), or its code where it shows one (`jpn`). The same letter again goes to the next match.
- **Ctrl+Z** undoes changes to recipes, groups, trims, track arrangements and episode names, and **Ctrl+Shift+Z** redoes them. A slider drag is one step, and the keys work right away with the slider still selected. In a text box, the same keys undo typing instead.
- The **Output** card opens the output settings: the folder, **MKV** or **MP4**, **Video only**, and **Edit the files in place** (names and flags written into the files themselves; see [Editing the files themselves](../how-it-works/existing-outputs.md#editing-the-files-themselves)).
- **Tracks** and **Metadata** each have one card and their own switch. Switching one off makes Amberkit ignore what is set there and copy the source's instead: with Tracks off every track is kept as it is, and with Metadata off the outputs keep the source's names and titles.

### Tracks

Click the Tracks card to edit the audio and subtitle tracks in the middle. Files in the selected file's group whose audio and subtitle tracks match share a **layout**, and each layout gets its own list, one below the other. A season's episodes might share one layout while the creditless opening and ending, with Japanese audio only, get a second. With many layouts the panel scrolls, and a table too wide for its box scrolls sideways. Files in other groups are not shown here, because they follow their own recipe.

Each list shows a layout's tracks in the order the outputs get them. Uncheck a track, **Fonts** or **Chapters** to leave it out; drag a track by its grip (or use its arrows) to move it among the others of its kind; change its **Language** or **Name**; and check **Default** (the track players pick first, one per kind) or **Forced** (subtitles shown even when subtitles are off). Audio tracks also have a **Format** (Copy, Opus, AAC or FLAC) and a **Bitrate** preset (Medium, High or Max, showing the bitrate for that track's channels; FLAC is lossless and keeps the source's bit depth), and an **Advanced** switch that swaps the two for the track's own FFmpeg arguments, checked as you type. The lists are as wide as the editor. **Reset** goes back to the source's tracks. **Uncheck all** in the Audio or Subtitles heading leaves out every track of that kind. A section with more than five tracks scrolls inside its own box, so a file with many subtitle languages keeps the page short. With *Fold away other audio (or subtitle) languages* on in Settings > Tracks, unchecked tracks in languages you did not list are folded under a **Show N more** row at the bottom of their section. Changes apply to every file of that layout in this group; other groups keep their own. See [Tracks](tracks.md).

A layout whose files are all unchecked is hidden until a file is checked again (the layout's heading says how many of its files are checked). Layouts keep their numbers either way, so Layout 3 is still Layout 3 when 1 and 2 are hidden.

**Switched off in the recipe.** When Tracks is switched off, what is set in this editor is not used: every track is copied from the source as it is. The editor says so at the top, and the check before Start warns when unchecked or changed tracks would be ignored.

### Metadata

Click the Metadata card to edit output names and titles in the middle: one list of the checked files in the selected file's group. Files in other groups are not shown here, because they follow their own recipe. See [Metadata](metadata.md).

Each file has two boxes:

- **Output name**: the finished file's name, without `.mkv`. Empty uses the source's name (or Settings > Defaults > Output naming pattern). Characters Windows does not allow in file names are left out.
- **Title**: the title stored inside the file, which players show. Empty keeps the source's title, shown in gray in the box.

Three buttons above the list fill them for every file shown: **Names from titles** names each output after its file's title (handy when sources are called `JJK_S01E01.mkv` but titled "Jujutsu Kaisen - S01E01 - Ryomen Sukuna"), **Titles from names** sets each title to its output name, and **Reset** empties the boxes. Two files given the same output name are refused when you press Start. A file with its own output name is listed by that name in the queue.

**Batch rename** (above the list, or Shift+F2) adds a row of pattern boxes under the column names and a checkbox on each episode. A pattern such as `Attack on Titan S01E(1,25)` counts 01 to 25 down the checked episodes, showing the result in every box until **Apply**. See [Batch rename](metadata.md#batch-rename).

**Fetch titles…** (above the list) opens a popup that fetches episode titles from TVMaze or TMDB, once one is turned on in Settings > Metadata. See [Fetch titles](metadata.md#fetch-titles).

**Link** (above the list) links names and titles for that group: typing in either box fills both, and the name leaves out characters a file name cannot have. Turning it on copies each typed name into its title. It stays on for that group of that folder while Amberkit is open.

**Typing into many names at once.** Click a file name in the list to select it; Ctrl+click adds or removes one, Shift+click or click-and-drag down the names selects a run, and Ctrl+A selects them all; clicking empty space in the editor, or Esc, clears the selection. Then click into one of their name boxes (or press **F2**) or title boxes: every selected box in that column gets its own cursor, shown blinking, starting at the end. Each cursor acts on its own box, as in a file manager's multi-rename:

- Typing, Backspace, Delete and paste happen at every cursor. So do characters typed with AltGr, and words finished in an input method (Japanese, Chinese, Korean): the word goes into every box when it is finished.
- Left and Right move every cursor by one character, and each stops at the ends of its own name, so in names of different lengths they can end up in different places. Home and End send them all to the start or the end.
- With Ctrl, Left and Right move by a word, and Backspace and Delete remove a word, in every box.
- Selecting text selects it in every box, shaded in each: Shift with the arrows, Home or End (each box's selection stops at its own ends), Ctrl+A for the whole text, or dragging or double-clicking in the box you are typing in (the same characters in the others). Typing, pasting, Backspace or Ctrl+X then replaces or removes the selection in every box; Left or Right without Shift closes it at its start or end.
- Clicking inside the box you are typing in moves every cursor to that place (or to the end of a shorter name).
- Boxes that were empty show the name they would get, and are only changed when you type. Esc, or clicking elsewhere, ends it.

**Switched off in the recipe.** When Metadata is switched off, what is set in this editor is not used: outputs keep the source's names and titles. The editor says so at the top, and the check before Start warns when typed names or titles would be ignored.

Unchecked files are left out of the list (the heading says how many), and come back in their place when they are checked again. **Names from titles**, **Titles from names** and **Reset** work on the files shown.

### Encoding

Click the Encode card in the recipe to open its settings in the middle. At the top, **Load a profile** copies a saved encoder profile into the recipe, **Save as profile** saves these settings for other recipes, and **Show command** opens the whole FFmpeg command (and VapourSynth script) a job would run for the selected file, with a button to copy it. A toggle switches between two modes:

- **Simple**, laid out in two columns: on the left, choose a video encoder (AV1, HEVC, H.264, the NVIDIA hardware encoders, or lossless FFV1), then constant quality or an average bitrate and a speed preset (slowest on the left, fastest on the right); on the right, the bit depth, a tune where the encoder has them, and whether to keep HDR (not wired yet: the switch remembers its setting, but HDR is not carried until milestone 2). The FFmpeg arguments these choices produce are shown underneath, so you always know exactly what will run. **Edit in Advanced** copies them over as a starting point.
- **Advanced**: type FFmpeg arguments yourself. **These are for the video stream only.** Audio, subtitles, fonts, chapters, and cover art are handled in Tracks, and titles in Metadata, so options such as `-c:a`, `-c:s`, `-map`, `-an` or `-metadata` are refused, and so are `-i`, `-y` and file names, because Amberkit supplies the input and output. A bare `-c` is refused too because it applies to every stream: write `-c:v`. Problems are listed above the box as you type, and a job cannot start until they are fixed. Only video encoding options are allowed: the codec (`-c:v`), each encoder's own quality and speed flags, encoder parameter strings (`-x265-params`, `-svtav1-params` and the like), `-vf` video filters, `-pix_fmt`, rate control (`-b:v`, `-maxrate`, `-bufsize`, `-crf`, `-cq`, `-qp`), GOP settings (`-g`, `-bf`, `-refs`), threads and tiles, and the video color tags. Any other option is refused by name. Inside parameter strings and filters, anything that reads or writes a file (`stats=`, `pass=`, `movie=`, a path) is refused, and `-c:v copy` is refused because it is not an encode: switch Encode off instead. The first time you open Advanced, a short explanation of these rules appears; after **I understand** it stays away, and the **Rules** button at the top right shows it again. Settings > Advanced > *Explain the rules when opening Advanced encoding* turns the first-time explanation back on.

Turning Encode off in the recipe copies the video as it is, which is only possible when no video layers are on.

**Benchmark the encoder.** Right-click the Encode card (or its heading) and choose **Benchmark the encoder…** to see how fast these encoder settings run at the output size, on their own. The popup shows the size and arguments it will time; **Run benchmark** queues it, and the result appears in the popup (and as a notification): frames per second, how many CPU threads the encoder kept busy, and the bitrate. Beside it is each model's speed from its own benchmark, with a **Benchmark it** button if it has none, and which of the two is the slower part of a job. See [The encoder benchmark](../how-it-works/video-pipeline.md#the-encoder-benchmark).

### The preview

The preview shows the selected file: its source, and the result of its group's recipe, as a job would make it. Moving a slider renders the frame again a moment after you let go. A file is indexed in the background after the folder opens (Sources shows **Indexing 45%**). The preview does not wait for it: until then frames are found by time, quick but now and then one frame off, and the note at the bottom of the picture says so. A model whose engine is not built yet is shown as a plain enlargement. See [The preview](../how-it-works/preview.md).

**Preview Encode.** The switch under the Encode card shows each frame after the encoder too, with its bitrate and the file size that would make, so you can tell whether the quality setting is enough. It asks first, since it makes the preview slower to respond. See [Preview Encode](../how-it-works/preview.md#preview-encode).

**Chapter markers.** Each triangle above the scrub bar marks the start of a chapter. Hover to see its name and time, or click to jump to that frame. Zooming into a trim shows only the chapters that start inside it. Unchecking **Chapters** in Tracks affects the export. You can still use the markers to navigate the source.

**Moving around.** Click or drag on the scrub bar below the picture. Left and Right step one frame, Shift+Left and Shift+Right one second. The bar above the picture shows the frame number, and the times beside the scrub bar the position and the length.

**Copying a frame.** Right-click the picture for **Copy source frame** and **Copy result frame** (with each frame's resolution, plus **Copy encoded frame** when Preview Encode is on). It copies a lossless PNG to the clipboard so you can paste it into an app or directly into a folder for A/B comparisons.

**Trim.** **I** (or the **In** button) starts the output at the frame shown, **O** (or **Out**) ends it there; the kept part is shaded on the scrub bar. Click the **zoom** button to the left of **In** to stretch the scrub bar across the trimmed range and keep the playhead inside it while fine-tuning (click again to zoom back out). **Shift+X**, or the × beside the buttons, keeps the whole file again. Each file has its own trim, kept in the project file, and Ctrl+Z undoes it.

### Comparing before and after

The buttons above the preview pick a compare mode (**C** switches between them):

| Mode | Shows |
| --- | --- |
| Split | Source on the left, result on the right. Drag the divider. |
| Side by side | Both frames next to each other at their real shape |
| Source / Result | One frame at a time. **Click and hold** on the picture to see the other one, and let go to come back. |

**Zoom** with the mouse wheel over the picture, the − and + buttons, or the zoom menu above the preview. The percentage is of the result's real pixels: 100% is one pixel of the output per screen pixel (after a 2× upscale of 1080p, 100% shows the 4K result pixel for pixel), and the most is 800%. The source is drawn at the same size beside it, so it is enlarged to match. The farthest out is 100% or **Fit** (the whole frame in view), whichever is smaller, so a large frame in a small panel, such as each half of Side by side, can still be seen whole. Zooming never jumps over Fit or 100%: a scroll that would pass one stops there first, and the next one carries on. The whole panel is the viewing area, so zooming in grows the frame until it fills the panel; in Side by side the two halves become tall crops of the same spot. When the frame is bigger than the panel, drag to move around, or use the middle mouse button; in Source and Result, a quick drag moves while holding still shows the other image. Double-click to go from the farthest-out view to 100% (or 200%) at the pointer, and again to come back. All compare modes share one zoom and position, and both are kept while another editor (tracks, encode) or another section (Library, Settings) is open, so coming back to the preview finds the same view. So are the frame each file was on, the compare mode and the bottom panel's height, until Amberkit closes. Shortcuts: Ctrl+= zoom in, Ctrl+- zoom out, Ctrl+0 to 100%.

The queue panel below can be dragged taller or shorter by its top edge, or collapsed to its tabs. It always leaves room for the preview.

### The queue, log and report

- **Queue** lists jobs in the order they will run. While a job runs, you can see its speed averaged over the last 10 seconds and its time left. When it finishes, you can see the total time and, for encodes, the average speed. **Clear finished** removes jobs that are done, failed or canceled. Double-click a job to open its report.
- **Reorder waiting jobs** by dragging a row with a grip. Drop it where the line appears, or press **Esc** to cancel. You can also right-click a row or focus it and press **Shift+F10**. Choose **Move up**, **Move down**, **Move to top** or **Move to bottom**. The current job keeps running and finished rows stay in place. Reordering a paused queue leaves it paused.
- **Engine builds** must run before the files and benchmarks that need them. The menu offers the earliest or latest allowed position when a build limits a move. To prioritize a file that needs a build further down the queue, move the build to the top first, then move the file just after it.
- **Pause the queue after this job** lets the running job finish. Nothing else starts until you press **Paused · Resume**.
- **Run again** queues a finished, failed or canceled file job with the recipe and names it had, replacing the output it wrote. The menu also lets you cancel a job, remove a finished row, open the output folder, or see the script and commands.
- **When the queue finishes**, the log shows how many jobs finished and how many failed. If Amberkit is in the background, you also get a desktop notification unless you turn it off in **Settings > General**. Under **When the queue finishes**, you can choose sleep or shutdown. You have one minute to press **Cancel**. Starting another job also stops the countdown. Canceling the last job or removing the last waiting job from a paused queue skips both the notification and the power action, even if earlier files finished. A benchmark alone never triggers either one.
- **Process priority** (Settings > Queue & performance): Low lets other programs go first while a job runs, for the job and the FFmpeg and VapourSynth it starts. It does not slow the GPU, and benchmarks always run at Normal.
- **Log** is the running record of what happened, newest at the bottom.
- **Report** shows one job: its route, how long it took, where its output went, its last log lines, and the exact VapourSynth script and FFmpeg command (rule 2). Settings > Advanced > Show scripts and commands opens them by default.

### Live performance

Double-click a running export in **Queue** to see **Live performance** in **Report**. When VapourSynth feeds FFmpeg, the queue also shows which side appears to be setting the pace. Hover over that label for details.

- **Processing limited** means FFmpeg usually has room for more frames. Decoding, a filter, or the model may be taking most of the time.
- **FFmpeg limited** means VapourSynth often waits to send frames. The encoder, muxing, or disk writes could be responsible.
- **Balanced** means neither side clearly stands out. **Warming up** appears while Amberkit gathers enough measurements. **Finishing** means VapourSynth has delivered its last frame.

**Overall** is the average speed since the job started. **VS delivery** and **FFmpeg output** show recent frames per second. **FFmpeg wait** estimates how much of the processing time VapourSynth spent waiting to send frames. The graph shows up to the last minute of FFmpeg output speed. A plain FFmpeg encode or remux has no separate VS stage, so the report omits VS delivery, wait, and the diagnosis.

**CPU**, **GPU**, and **VRAM** include other programs on the computer. GPU readings cover the first NVIDIA GPU, named in the report. Dedicated video encoding can be busy even when GPU activity looks low. A dash means no reading was available.

When the export finishes, the report shows averages and keeps the graph until you remove the job or close Amberkit. Very short exports may finish before there is enough data for a diagnosis, hardware reading, or graph. Use the separate model and encoder benchmarks to measure their individual speeds.

How a job runs is described in [the video pipeline](../how-it-works/video-pipeline.md); the [first upscale](first-upscale.md) walkthrough goes through it from start to finish.

## Library

Recipes, **VS Filters** (VapourSynth filters), encoder profiles and **Models** (the AI models used for upscaling; only needed if you upscale). The buttons at the top right switch between tiles and a list. Double-click an item to open it; right-click for more.

Using something from the Library (double-click, or right-click > use) applies it and takes you back to Work, with the part it changed open. **Rename…** (right-click, or F2) renames any of your own recipes, VS filters, encoder profiles and models, and gives it a description; built-in ones are read-only. Renaming keeps the item's file and id, so recipes and projects that use it keep working.

- **Recipes**: double-click one to use it for the selected file's group. Right-click to duplicate it, open the recipes folder (to share a file) or delete one of your own. **Import** adds a recipe file someone shared.
- **VS Filters**: double-click one to add it to the recipe of the selected file's group. Right-click to duplicate a filter as your own, open the filters folder, or delete one of your own. **Import** adds a filter file someone shared; it is a script, so read it first.
- **Encoder profiles**: double-click one to load it into the recipe's Encode part. Save one from the Encode editor's **Save as profile**.
- **Models**: each tile shows the model's description (Rename to write one; until then, its scale, architecture and precision). Engines are not listed: Amberkit builds one for each picture size the first time a job needs it.

### Library groups

Each Library tab has its own groups. For example, you can keep **Blu-Ray** and **Web Rip** recipes separate, then make **Custom** and **Imported** groups in VS Filters. The filter tags still describe what the filters do. Organizing the Library leaves the menus in Work and the files in your project alone.

- Click **New group**, type a name, and press Enter. Groups are one level deep. Click a heading to fold or open it. Amberkit remembers the order and which groups are folded in both tile and list views.
- New, duplicated, and imported items appear at the front of **Ungrouped**. Amberkit's own items start in **Built-in**. When the tab is first organized, Built-in starts folded if you already have items of your own. You can move a built-in item without changing its file.
- Drag an item onto a heading to put it first, even in a folded group. Drop beside a tile or above or below a row to choose the exact position. The accent line marks the insertion point.
- You can also right-click an item and choose **Move to group…**. Pick an existing group or choose **New group…** to create one and move the item in one step.
- Drag a group by the grip beside its heading to reorder groups. **Ungrouped** stays at the top. The **…** menu on a heading also lets you move the group up or down.
- Use the heading menu to rename or remove a group you created. Removing it puts its items at the front of **Ungrouped**. You can also focus a heading and press **F2** to rename it or **Shift+F10** to open its menu.

## Settings

Categories run down the left; the search box finds any setting by name. Settings opens on **General** and remembers the last category you looked at until Amberkit is closed.

Color themes are at the bottom of **Appearance**. See [Adding a color theme](themes.md).
