# The preview

The preview shows the selected file's frames: the **source**, and the **result** of its group's recipe as the encoder would get it, after every video layer and the conversion to the encode's bit depth. It follows the recipe as you change it: move a slider, and the frame is rendered again a moment after you let go.

## Comparing a cropped picture

With the built-in **Crop** layer on, **SOURCE · CROPPED** shows the part of the original frame kept in **RESULT**. Split, Side by side, Source, Result and press-and-hold all use the same framing, zoom and pan. For example, taking 40 pixels off each side of a 1998×1080 picture shows the center 1918×1080 on the source side. Turn Crop off to see the full frame again.

Amberkit follows each Crop layer's actual edges, including rounding for the video format and crops after a Resize or Model. Amberkit cannot infer the framing of arbitrary custom scripts. **Preview Encode** already compares two versions of the result, so the crop applies once.

For cinema XYZ video, turn on **Preserve Colors → DCP correction → Correct source preview** to compare the same colors before and after upscaling. The **CORRECTED SOURCE** label means the source uses the first layer's color correction. Crop alignment still applies. Turn the switch off to see the standard XYZ conversion again. The result and export are the same in either position.

## Where frames come from

Frames are rendered by a **preview worker**, a process of its own that Amberkit starts the first time a frame is wanted and keeps running. It runs the same VapourSynth script a job would (rule 2), with two differences:

- A model whose engine is not built yet is stood in for by a **plain enlargement** to the model's scale, so the size and the layers after it are right. The preview says so. The engine is built before the first job, or with **Build now** in the Model layer, and the preview then shows the real model.
- There is no trim: the whole file can be looked through, with the trim shown on the scrub bar.

The worker keeps the last few scripts open and loaded engines in memory, so the next frame of the same script costs only decoding it (a few milliseconds), and a change to a slider costs only running the layers again. Pictures reach the window **uncompressed**, exactly the pixels a job makes, so fine detail can be judged at 800%. Frames already shown are kept, up to Settings > Preview > **Preview cache size**, so going back to them is instant.

**Preview GPU memory.** The preview keeps one model script open with one session per model. When a setting change requires a new model script, the worker releases the previous script and its filter callbacks before creating the new sessions. The last two engines can stay loaded for quick switching. GPU memory can stay above idle, but repeated edits to the same recipe should settle at a similar level. **Preview cache size** controls rendered pictures in system memory.

**Sharing the GPU with jobs.** When an engine build or a VapourSynth job starts, Amberkit stops the preview worker, even in the middle of a frame, to release its GPU memory. While the job runs, the preview shows models as a plain enlargement and says so. When the job ends, the preview renders the frame with the model again. Remuxes and plain re-encodes leave the worker running.

Settings > Preview > **Preview resolution** sends half- or quarter-size pictures: quicker for very large results (a 4× upscale of 1080p), with less detail when zoomed in.

HDR sources are shown as their numbers say, without tone mapping, so they look flat and washed out on a standard screen. The output is not affected.

## Preview Encode

The **Preview Encode** switch, right under the Encode card, shows what the encoder will make of the picture: compression artifacts, banding, smeared grain, and how many bits it takes. Turning it on asks first, because it makes the preview slower to respond (Settings > Prompts can remember the answer). It stays on until you turn it off or close Amberkit.

With it on, each frame is shown as usual first, then, once you have stopped on it for a moment, Amberkit encodes about a second around it with the recipe's own encoder settings (the same arguments a job uses, Keep HDR included), decodes it back, and shows that frame. A second is enough for the encoder to work as it does in a whole file: the frame in the middle gets the quality a frame there would really get, not the extra quality of the first frame after a cut.

- **Split** and **Side by side** compare the result before encoding (**RESULT**) with the encoded one (**ENCODED**); the compare buttons read *Result* and *Encoded*, and holding on the picture switches between them.
- The **ENCODED** caption shows that second's bitrate, and the note at the bottom how big the whole file would be at that rate. Quiet scenes take far fewer bits than busy ones, so try a few places; with a target bitrate (instead of a quality value) the encoder spreads bits over the whole file, so one second says little.
- Each encoded frame takes about as long as the encoder needs for a second of video: about 2 seconds with HEVC on a 1080p episode, 3 to 4 with AV1, more on slower presets and larger results. Scrubbing stays quick: moving on gives up an encode still running, and the encoded frame follows when you stop.
- With Encode off (the video copied), there is nothing to encode, so the switch is hidden.

## Indexing

To go to an exact frame, the VapourSynth source (BestSource) first reads the whole file once and keeps an **index** of where each frame is. That takes about half a minute for a 24-minute 1080p episode. It is kept in Amberkit's cache folder (`index`), so it happens once per file, and the first job on the file uses it too.

When a folder opens, Amberkit indexes its files **in the background**, one at a time in list order, at the lowest priority so the window and other programs stay quick. Sources shows **Indexing 45%** on the file being indexed. The file you select goes to the front. While a job runs, no new file is started (the one being indexed finishes, at the lowest priority).

**The preview never waits for indexing.** Until a file is indexed, FFmpeg decodes a few frames around the one wanted straight into the preview worker, jumping there by time without reading the file first. A new place in the file then takes about half a second (on a 1080p HEVC episode; most of it is decoding from the nearest keyframe), the next frames a few hundredths. Once indexed, a jump takes about a fifth of a second. A frame found by time is now and then one off the number a job gives it, so the note at the bottom of the picture says **not indexed yet** (or **indexing 45%**) until then; the frame is then asked for again, exactly.

## Moving around

| Do | How |
| --- | --- |
| Go to a place | Click or drag on the scrub bar |
| One frame back / forward | Left / Right, or the arrows beside the bar |
| One second back / forward | Shift+Left / Shift+Right |
| From the scrub bar (after clicking it) | Left and Right step frames, Shift with them 1% of the file, Page Up / Page Down 10%, Home / End to the ends |
| Switch compare mode | C (Split, Side by side, Source, Result) |

The preview remembers where you were in each file while Amberkit is open. The bar above the picture shows the frame number; the times beside the scrub bar are the position and the length.

## Copying a frame

Right-click the preview picture to copy the current frame as a lossless PNG at the preview's full pixels:

- **Copy source frame** (with its resolution, e.g. `1920×1080`)
- **Copy result frame** (with its resolution, e.g. `3840×2160`)
- **Copy encoded frame**, when **Preview Encode** is on and the encoded frame is ready

**Copy source frame** includes the edges hidden in the comparison, at the chosen preview resolution. With **Correct source preview** on, the command reads **Copy corrected source frame** and includes the DCP correction. **Copy result frame** includes the recipe's crop.

In the Amberkit window, the clipboard receives both the PNG image (for pasting straight into chat apps, image editors or viewers) and a cached `.png` file (named after the file, frame number, kind and time, kept under Amberkit's cache folder) so **Ctrl+V** in a folder pastes the PNG file directly for side-by-side A/B comparisons. In browser mode (`amberkit serve`), it copies the PNG image through the browser clipboard.

## Trim

A trim keeps part of a file: from the **In** frame to the **Out** frame, both kept.

- **I** (or **In**) starts the output at the frame shown; **O** (or **Out**) ends it there. The kept part is shaded on the scrub bar, and the buttons show its times.
- The **zoom** button to the left of **In** stretches the scrub bar across the trimmed range and limits the playhead (dragging, arrows and step keys) to it, making fine adjustments easier without changing the trim or export. Click it again to show the whole timeline.
- **Shift+X**, or the × beside them, clears it. Ctrl+Z undoes a trim like other edits.
- Each file has its own trim. It is kept in the project file.

In a job, the trim cuts everything together: the video, and the audio, subtitles and chapters copied from the source. Chapters after the Out frame are left out, and the rest are moved to where their moment now is. The output is checked against the trimmed length.

- When the video is encoded, it is cut on the exact frames, and the copied audio and subtitles start with it.
- When the video is copied (Encode off: a remux), it can only start at a keyframe, so the output starts at the keyframe before the In frame, with the audio and subtitles from the same moment. The check before the job says how many seconds early that is; an In frame on a keyframe starts exactly there. The check after the job expects the output to be longer by just that much.
- Copied audio is cut at its own packets, a few milliseconds from the frame.

Amberkit uses the average frame rate to convert trim points into times. If the frame rate varies, the cut can miss the selected frame. Amberkit [checks frame timing before you start](video-pipeline.md#timing-shape-and-size).
