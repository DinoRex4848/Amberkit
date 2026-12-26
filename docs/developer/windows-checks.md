# Windows checks

Things to try on Windows, collected for one testing session at the end instead of a run per milestone. Whenever a change touches something that behaves differently on Windows (paths, processes, file locking, the window, drivers), add it here in the same change. Check items off or delete them once they pass; anything that fails becomes a bug to fix.

Setup each time: in the Amberkit folder, `git pull`, then `powershell -ExecutionPolicy Bypass -File scripts\dev-setup.ps1`, then `scripts\run.bat`.

## Keyboard shortcuts

- [ ] In **Settings > Keyboard**, record a combination with Ctrl and Shift, a function key, Space and a punctuation key. Check Esc cancels recording. Search for an action and reassign a key owned by a hidden row. Check the hints and actions after reopening Amberkit.
- [ ] Check normal typing, AltGr and Ctrl+Z in a text box. Try F2 on a Library item, Shift+F10 on a source, and Alt+Up on a layer.
- [ ] Clear one shortcut and export to a folder with spaces and non-English characters. Reset all, import the file, and verify the cleared key stays unassigned. Cancel each picker and try exporting over a locked file. The original should survive a failed write.

## From milestone 1

Milestone 1 was run on Windows once (a full model upscale worked). These came after that run.

### Canceling and closing

- [ ] In a project with hundreds of long output names, change the last name and immediately press Alt+F4. Reopen the folder and check the name. Repeat while another save is in progress.
- [ ] Lock the project file so Windows prevents replacement. Change a name and close. The window should stay open and explain the failure. Release the lock and close again. Check the new name on reopening. Also try **Close without saving** while locked and check that the prior file survives.

- [ ] Start a model job and **cancel** it partway. The job says Canceled and the `.partial` file in the output folder disappears within a few seconds. (Windows keeps open files locked; Amberkit now retries the delete.)
- [ ] Start a model job and **close Amberkit** mid-job. Amberkit's own dialog appears; choose **Stop it and close**. The window closes and the `.partial` file is gone.
- [ ] Start a model job and **end Amberkit from Task Manager** (end the `python.exe` running the app). Within a few seconds the worker `python.exe` and `ffmpeg.exe` disappear from Task Manager too, and the GPU goes idle. (The worker watches for its app going away.)
- [ ] Cancel a job while it says **Checking the output**: it ends as Canceled, not Done.

### Jobs

- [ ] Open an MKV whose video has no duration tag and whose last subtitle ends a minute after the picture. Use a path with spaces and non-English characters. Check that the timeline ends with the picture, a full export passes verification with both the video and subtitle intact, and the output can be renamed immediately.
- [ ] Drag waiting jobs in both directions in a long queue at 125% and 150% scaling. Check the drop line, scrolling near the edge, Esc to cancel, and the right-click menu with Shift+F10. Try moving a file before its engine build. Reorder while running and paused, then resume and check the actual run order.
- [ ] Start an upscale of a variable-frame-rate phone video and check that the warning names the file before work starts. Check **Run again** and a trim with video layers off. A full-length remux and an ordinary constant-rate file should give no timing warning. Remember the answer, then reset it under **Settings > Prompts**.

- [ ] Open a **12-bit XYZ JPEG 2000** movie. Compare a frame before and after indexing, then run a short Crop → Model → Recover Detail upscale. Check that the preview colors agree and the output has BT.709 primaries, transfer and matrix.
- [ ] Open a project with the old **DCP Color** filter. Check that it opens as **Preserve Colors → DCP correction** above Crop with the same settings. Try Test, both Color only positions and Strength 0. Check that a trimmed encode matches the Result preview and uses the correct frames.
- [ ] Switch **Correct source preview** on and off. Only Source should change color. Check that the copied source includes the correction and the full uncropped frame. Confirm the switch stays on after reopening the project and hides in the other modes.
- [ ] On a Blu-ray, add **Preserve Colors** below Model. Try Chroma only, Color and brightness, and Color matching. Check that Color only stays hidden and that a short encode matches Result. Try adding the same layer after Model on a project that already has DCP correction first.
- [ ] An **MP4 source with text subtitles** (phone or web video with captions): the job finishes and the subtitles are in the MKV as SRT.
- [ ] **Uncheck a subtitle and Fonts** in Tracks, run a job, and check the output has neither.
- [ ] A source path with **spaces and non-English characters**, in the source folder name and the output name.
- [ ] **FFmpeg installed through a shim** (Scoop or Chocolatey) is found and runs. Amberkit no longer follows the shim to its target.
- [ ] **Convert a .pth model** (PyTorch on Windows) and build its engine.
- [ ] Run a **model upscale job** (and switch preview settings several times on a model recipe) on Windows: the single-context dual-stream CUDA runner (`trt_runtime.Runner`), blocking event sync (`cudaEventBlockingSync`), `core.create_video_frame`, and VapourSynth thread cap work cleanly, CPU stays low during model-only runs, and GPU memory is released when preview scripts reload.

### VS filters (milestone 2)

- [ ] **Denoise (Light)** runs: KNLMeansCL uses OpenCL through the NVIDIA driver on Windows.
- [ ] Every built-in filter in one job (Deinterlace, Crop, Resize, both denoisers, Deband, Sharpen, Grain): the plugin wheels for Windows load.
- [ ] **Deep Clean** with every option on (Denoise 9, Dehalo, Anti-alias, Descale 720): the vsjetpack plugin wheels load, and BM3D runs on the GPU through vszipcu. Then with BM3D switched to DFTTest.
- [ ] **Test** in the script editor, on a file with spaces and non-English characters in its path: it takes about a second, even the first time.
- [ ] After a job, BestSource's index is in `%LOCALAPPDATA%\Amberkit\Cache\index`, not in a `bsindex` folder in your user folder.
- [ ] **Save as a new filter**, then find it in the filters folder (`%APPDATA%\Amberkit\filters`) from the Library.

### Recipes and projects (milestone 2)

- [ ] Save recipes called **CON**, **NUL** and **日本語のレシピ**: each saves, and all show in the list. Name an output **CON** in Metadata: the job writes `CON_.mkv`.
- [ ] A recipe whose output folder is a **Linux path** (`/mnt/out`, from a file made on Linux): the job refuses it and says the folder is from another computer.
- [ ] Output folder **inside the project folder** on another drive: `amberkit-project.json` keeps it relative (`"folder": "Done"`), and reopening shows the full path again.
- [ ] Open a season folder whose project file holds a **script from someone else**: the layer says so, Start refuses, and **Trust this script** lets it run.

- [ ] Save a recipe, then open a folder on another drive: `amberkit-project.json` appears beside the videos, with file names only.
- [ ] Settings > Storage > Project files > In Amberkit's data folder: nothing is written to the video folder.
- [ ] A read-only folder (a network share): Amberkit says once that the project is not being saved, and keeps working.

### Outputs and the queue (milestone 2)

- [ ] Open a path with spaces and non-English characters containing a video with fonts, chapters and cover art. Click chapter markers and check the time and title, then zoom to a trim. Export MKV with and without cover art and verify the fonts stay. Check that canceling the job releases the temporary images in the job folder.

- [ ] **MP4** output of a file with ASS subtitles and fonts: it plays in the Windows Films & TV app, with the subtitles as text.
- [ ] **Keep HDR** with an HDR10 source to HEVC and to AV1: Windows reports the output as HDR (MediaInfo, or the file's Properties).
- [ ] **Keep the source's modified time**: the output's date in Explorer matches the source's.
- [ ] **Pause the queue after this job**, then **Resume**; **Run again** on a finished job replaces its output.
- [ ] **Show in file manager** on a source opens Explorer at its folder.
- [ ] **Live performance**. Run a VapourSynth export for at least 30 seconds. Double-click the running job and check that output speed, VS delivery, estimated wait, CPU, GPU, VRAM, and the graph update. Check the averages after it finishes. Try a plain FFmpeg encode, cancel a job, and run another. Verify there is no orphaned FFmpeg process or flashing console. On a PC without NVIDIA drivers, check that CPU and output speed still work and GPU readings show a dash.
- [ ] **Encoder benchmark** (right-click the Encode card): it finishes with an fps figure and a number of **CPU threads busy** (read from the process's times on Windows, a different path from Linux). Cancel one while it prepares or encodes: `frames.y4m` and `encoded.mkv` are gone from the job's folder afterward.

### The preview (milestone 3)

- [ ] At normal and high display scaling, drag the inner edges of **Sources** and **Recipe**. Check that each divider follows the pointer and stops at both limits. Resize the window, switch to Library and back, and double-click each divider to restore automatic sizing.
- [ ] Trim one of two sources. Verify that only its row shows a magnifying glass, including after reopening the folder. Check the range on hover and press **Shift+X** in the preview to clear it.

- [ ] Open a folder of episodes: Sources shows **Indexing N%** on one file at a time, and Task Manager shows its `python.exe` at **Low** priority. The window stays smooth meanwhile.
- [ ] After indexing, the index files are in `%LOCALAPPDATA%\Amberkit\Cache\index`, and reopening the folder does not index again (no "Indexing" shown). This checks how BestSource lays out its index folders on Windows, which `indexer.index_file` guesses.
- [ ] Scrub, step with Left/Right, and switch compare modes on a model recipe: frames appear in well under a second, and the model stand-in note disappears once its engine is built.
- [ ] Crop more from the left than the right, then zoom and pan. Check that edges stay aligned when dragging Split and holding on Source or Result. Try Quarter preview resolution, a crop after Model, and Preview Encode. Copy source frame should still include the edges.
- [ ] A file path with **spaces and non-English characters**: the preview shows it, before and after indexing.
- [ ] Close Amberkit while the preview has frames shown and a file is indexing: no `python.exe` is left in Task Manager.
- [ ] **Preview Encode** with HEVC, AV1 and NVENC: the encoded frame appears after a few seconds, with a bitrate; step through several frames (a still-open `encoded-N.mkv` would show up as an error on the second), and the preview's `encoded-*` files do not pile up in `%LOCALAPPDATA%\Amberkit\Cache\preview`.
- [ ] Start a job during a slow Preview Encode, and close the window during one: both happen at once, without waiting for the frame.
- [ ] Scrub away during a slow Preview Encode (AV1, a slow preset): the picture follows at once, and no `cancel-*` files are left in the preview cache.
- [ ] Set a **trim** (I and O) and run the job: the output starts and ends at those frames, with audio in sync.
- [ ] Trim with Encode off (a remux), with the In frame a few seconds after a keyframe and once on a keyframe: the job passes its check, audio is in sync, and chapters land on their moments.
- [ ] Preview a model recipe, then Start a model job: the job runs (Task Manager's GPU memory for the preview's `python.exe` drops away), the preview says the GPU is busy, and the model comes back in the preview when the job ends.
- [ ] Preview a model followed by a filter that uses a VapourSynth frame callback. Change the filter strength to several different values, waiting for each result. Check that the preview worker's dedicated GPU memory settles after warmup and that stepping through frames still works.
- [ ] Right-click the preview picture and choose **Copy source frame** and **Copy result frame**: pasting (`Ctrl+V`) into Paint or Discord pastes the lossless image, and pasting (`Ctrl+V`) directly into a Windows Explorer folder creates the `.png` file with the full frame dimensions.

### Library groups

- [ ] Make a group with a non-English name in each tab. Drag tiles and rows within a group, onto a folded heading, and between groups. Check the insertion line at 125% and 150% display scaling. Drag the heading grip to reorder groups.
- [ ] Use **Shift+F10** on an item and choose **Move to group…**. Restart Amberkit and check that group order, item order and folded headings survive. Remove a group and check that all its items return to Ungrouped.
- [ ] Lock one tab's file in the `library-groups` data folder and move an item. Check for a readable error and verify the original arrangement survives. Unlock the file and try again.

### The window

- [ ] Typing into **several episode names** at once with **AltGr** characters (@, €, { on a German or French keyboard) and with the **Japanese IME**: each box gets the character or word once, at its own cursor.
- [ ] **Rename a bare .onnx model** in the Library while its engine is being built: a plain message says it is in use, and renaming works once the build is done (no empty folder is left behind).
- [ ] Change a name and **close Amberkit within a second**: reopening the folder shows the change.

- [ ] **G-Sync** drops the monitor to about 50 Hz while Amberkit is open. Try the two fixes in [follow-ups](follow-ups.md#windows-g-sync-drops-the-monitor-to-about-50-hz-milestone-1), one at a time, and note which keeps the full refresh rate.
- [ ] **Refresh files** (right-click the empty space in Sources, or F5) picks up a file added in Explorer, and preserves checkbox states and typed names.
- [ ] **Models folder** and **Engines folder** buttons in Library open Explorer at the right place.
- [ ] Tracks: convert a 5.1 audio track (a Blu-ray's TrueHD if you have one) to Opus, another to FLAC, and remux with the FFmpeg you use on Windows (gyan.dev's has libopus): the Opus track is 5.1, the FLAC track keeps 24 bits (MediaInfo or `ffprobe -show_streams` shows `bits_per_raw_sample=24`).
- [ ] Tracks: rename a track with non-English characters (Japanese, accents) and give it another language, then remux: the output's track menu in a player shows the name and language, and the default and forced flags hold.
- [ ] Rename episodes with a pattern containing characters Windows does not allow in file names (`:`, `?`): they are left out of the output names.
- [ ] Title lookup with TVMaze and with a TMDB key: titles arrive, with Japanese or accented titles intact. Saving the TMDB key writes `keys.toml` beside `settings.toml` (Windows gets no owner-only mode here; check the key is not in the settings file), and Forget removes it.
- [ ] Existing outputs: with MKVToolNix installed in Program Files (not on PATH), change only an episode's title and Start: the output is edited in place (the log shows the mkvpropedit command). Try it while the output is open in a player (a locked file): the job fails with a plain message, and the output is unharmed.
- [ ] Rename an output (new name only) and Start: the file is renamed, also when the output folder is on another drive than the project (then only outputs at the new name's place are found, which is expected).
- [ ] Edit the files in place (Fix names and metadata) on a file that is shown in the preview (BestSource or the preview worker may hold it open): the edit works, or fails with a plain message, and the file stays playable.
- [ ] Existing outputs: uncheck a track of a finished episode while its output is open in a player, and Start (a remux that replaces the output): a plain message if the output cannot be replaced, and the old output stays whole.
- [ ] Change the recipe's output folder to one on another drive (and to one that does not exist yet), then Start on a finished episode: the kept output is moved (copied across drives), not made again.
- [ ] Change only the case of an output name (`episode 1` to `Episode 1`) and Start: the file ends up with the new case (NTFS treats both names as the same file).
- [ ] Settings > Tools & runtime > MKVToolNix > Use my own, with a folder holding `mkvpropedit.exe`: in-place edits use it.
- [ ] Show command for a file with Japanese or accented characters in its name, on the in-place and kept-output routes: the command is quoted so it runs when pasted into a terminal.
- [ ] An mkvpropedit failure (a read-only file, for one) shows its message readably, also with a non-UTF-8 console code page.
- [ ] Model catalog: download a weights model on Windows (Amberkit's catalog has no ONNX entry now; add one through a catalog address of your own to try that path), also behind a proxy if you use one: both download, pass their checksum, and appear in Library > Models; the license links open in the browser.
- [ ] Library > Models: Benchmark at 1920×1080, Delete its engines, Delete a model, and Engines > clear, on Windows. Deleting a model whose engine a preview or job just used may meet a locked file: a plain message, and nothing half-deleted.
- [ ] Settings > Models & engines > Engine shapes > Dynamic: one engine is built for a folder of mixed sizes, and jobs at each size use it.
- [ ] Library > Models > Open… on a model: Show in folder opens the folder holding its file in Explorer, and the license and page links open in the browser. Right-click > Build a dynamic engine builds one with Engine shapes on Static.
- [ ] A catalog whose address ends in `..\..\x.onnx`-style backslashes downloads under the model's id inside Amberkit's cache folder, nowhere else; an id such as `con` is refused.
- [ ] Settings > Queue & performance > **Memory limit**: a job script carries `core.max_cache_size` (and omits it at `0`), and converting audio on an episode whose sparse subtitle track ends early keeps FFmpeg memory flat and passes the audio-lead check.

### When the queue finishes (before milestone 6)

- [ ] Queue a short job, then click another program so Amberkit is not in front: when it finishes, a Windows notification says the queue has finished, and the taskbar button flashes. Clicking the notification brings Amberkit forward. The tray icon goes away by itself after about 15 seconds. With Amberkit in front, no notification.
- [ ] Settings > General > When the queue finishes > Put the computer to sleep: after the job, the countdown dialog shows; **Cancel** stops it. Left alone, the computer sleeps after a minute. (With hibernation switched on in Windows, Windows may hibernate instead; note which.)
- [ ] The same with **Shut down the computer** (save your work first): Windows shuts down after the countdown.
- [ ] With sleep selected, let one file finish and cancel the last running file. Repeat with the queue paused and remove the last waiting file, then run a benchmark. Neither case should start a countdown.
- [ ] Settings > Queue & performance > Process priority > Low: during a job, Task Manager > Details shows the worker's python.exe, FFmpeg and VSPipe (if any) at **Below normal**. A benchmark runs at Normal.
