# The preview

The preview shows the selected file's frames: the **source**, and the **result** of its group's recipe as the encoder would get it, after every video layer and the conversion to the encode's bit depth. It follows the recipe as you change it: move a slider, and the frame is rendered again a moment after you let go.

## Where frames come from

Frames are rendered by a **preview worker**, a process of its own that Amberkit starts the first time a frame is wanted and keeps running. It runs the same VapourSynth script a job would (rule 2), with two differences:

- A model whose engine is not built yet is stood in for by a **plain enlargement** to the model's scale, so the size and the layers after it are right. The preview says so. The engine is built before the first job, or with **Build now** in the Model layer, and the preview then shows the real model.
- There is no trim: the whole file can be looked through, with the trim shown on the scrub bar.

The worker keeps the last few scripts open and loaded engines in memory, so the next frame of the same script costs only decoding it (a few milliseconds), and a change to a slider costs only running the layers again. Pictures reach the window **uncompressed**, exactly the pixels a job makes, so fine detail can be judged at 800%. Frames already shown are kept, up to Settings > Preview > **Preview cache size**, so going back to them is instant.

Settings > Preview > **Preview resolution** sends half- or quarter-size pictures: quicker for very large results (a 4× upscale of 1080p), with less detail when zoomed in.

HDR sources are shown as their numbers say, without tone mapping, so they look flat and washed out on a standard screen. The output is not affected.

## Indexing

To go to an exact frame, the VapourSynth source (BestSource) first reads the whole file once and keeps an **index** of where each frame is. That takes about half a minute for a 24-minute 1080p episode. It is kept in Amberkit's cache folder (`index`), so it happens once per file, and the first job on the file uses it too.

When a folder opens, Amberkit indexes its files **in the background**, one at a time in list order, at the lowest priority so the window and other programs stay quick. Sources shows **Indexing 45%** on the file being indexed. The file you select goes to the front. While a job runs, indexing waits.

Until a file is indexed, the preview still shows it at once: a block of frames around the one wanted is cut out with FFmpeg, which jumps straight there by time. A frame found by time can be a frame or two off the one a job would number the same way, so the preview says so until the file is indexed; it then asks for the frame again, exactly.

## Moving around

| Do | How |
| --- | --- |
| Go to a place | Click or drag on the scrub bar |
| One frame back / forward | Left / Right, or the arrows beside the bar |
| One second back / forward | Shift+Left / Shift+Right |
| From the scrub bar (after clicking it) | Left and Right step frames, Shift with them 1% of the file, Page Up / Page Down 10%, Home / End to the ends |
| Switch compare mode | C (Split, Side by side, Source, Result) |

The preview remembers where you were in each file while Amberkit is open. The bar above the picture shows the frame number; the times beside the scrub bar are the position and the length.

## Trim

A trim keeps part of a file: from the **In** frame to the **Out** frame, both kept.

- **I** (or **In**) starts the output at the frame shown; **O** (or **Out**) ends it there. The kept part is shaded on the scrub bar, and the buttons show its times.
- **Shift+X**, or the × beside them, clears it. Ctrl+Z undoes a trim like other edits.
- Each file has its own trim. It is kept in the project file.

In a job, the trim cuts everything together: the video, and the audio, subtitles and chapters copied from the source. The output is checked against the trimmed length.

- When the video is encoded, the cut is on the exact frames.
- When the video is copied (Encode off: a remux), it can only start at a keyframe, so the output starts at the keyframe before the In frame. The check before the job says so.
- Copied audio is cut at its own packets, a few milliseconds from the frame.

Trims assume a constant frame rate, as Amberkit's jobs do today (variable frame rate sources are a [follow-up](../developer/follow-ups.md#variable-frame-rate-sources-before-release)).
