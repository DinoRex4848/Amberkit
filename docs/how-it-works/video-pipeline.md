# The video pipeline

What happens when you press **Start**, and why.

## One job, one file

A job is one source file plus its group's recipe. When the queue reaches a job, Amberkit plans it again from scratch: it reads the file, works out the route, writes the script and the commands, then runs them in a separate worker process. A crash in a plugin or the GPU driver ends that one job, not the app.

## Routes

Amberkit takes the lightest route that gives what the recipe asks for (rule 4):

| The recipe has | Route | What runs |
| --- | --- | --- |
| Video layers switched on | **VapourSynth → encode → mux** | A VapourSynth script decodes the source and runs the layers; its frames are piped into FFmpeg, which encodes them and copies everything else from the source in the same pass |
| No video layers, Encode on | **Encode → mux** | FFmpeg alone |
| No video layers, Encode off | **Remux** | FFmpeg copies every stream as it is |

A layer that is switched off, or set to 0, is left out of the job entirely (rule 7). So a recipe whose only layer is Recover Detail at 0 takes the Encode route.

## The VapourSynth route, step by step

```
source file
  → BestSource: frame-accurate decoding
  → for each model layer:
        picture to RGB (16- or 32-bit float, to match the engine)
        → the model's TensorRT engine (single context, overlapped compute and transfer streams)
        → back to YUV (32-bit float) when another layer follows; left in RGB when it is the last layer
  → Recover Detail, if it is on
  → to 4:2:0 YUV at the encoder's bit depth, with error-diffusion dithering
  → piped to FFmpeg as Y4M
  → FFmpeg: encode, and copy audio, subtitles, fonts, chapters, cover art and file tags from the source
  → written as <name>.partial.mkv
  → checked, then renamed to <name>.mkv
```

When piping VapourSynth into a software encoder (SVT-AV1, x265, x264), the worker caps `vs.core.num_threads` to half the logical CPU threads (matching the physical core count on SMT processors) so VapourSynth filters and the encoder do not oversubscribe the CPU; hardware encoders (NVENC, QSV, AMF, VAAPI, VideoToolbox) leave nearly all threads for VapourSynth. A user script that sets `core.num_threads` explicitly overrides this.

Settings > Queue & performance > **Memory limit** (default 8 GB; 0 leaves VapourSynth's default) writes `core.max_cache_size = min(core.max_cache_size, …)` into job scripts and applies the same cap to the preview worker, keeping VapourSynth's frame cache from growing to half of system RAM when multi-frame filters are active without ever raising it above VapourSynth's default on machines with less memory. FFmpeg's and the encoder's own memory is not counted by it.

BestSource reads frames exactly, which needs an index of the file: the first time a file is opened, it is read through once (a pass that takes some seconds to half a minute for an episode). The index is kept in Amberkit's cache folder (`~/.cache/Amberkit/index` on Linux, `%LOCALAPPDATA%\Amberkit\Cache\index` on Windows), so later jobs on the same file start right away. The cache can be deleted at any time; it is made again when needed.

The script is a plain `.vpy` file. The **Report** tab shows it, with the FFmpeg command and the job folder it was written to (rule 2). It can be run by hand with `vspipe` from Amberkit's environment.

## Color

- The source's color matrix decides how YUV becomes RGB for the model and back again. A file with no matrix tag is treated as BT.709 when it is 720 lines or taller, and BT.601 below that.
- Limited and full range are honored on the way in and on the way out.
- The output carries the source's color primaries, transfer and matrix tags, so players show it the same way.
- On the VapourSynth route the output's matrix tag is always the matrix the picture was converted with. An untagged SD source is converted with BT.601, and its 2× or 4× output, which is HD and would otherwise be read as BT.709, is tagged BT.601 to match.
- An RGB source (such as a screen recording) becomes YUV with the same matrix rule: BT.709 at 720 lines and up, BT.601 below.
- For 12-bit cinema XYZ video (`xyz12le` or `xyz12be`, often JPEG 2000 in a DCP remux), Amberkit converts SMPTE ST 428 to full-range 16-bit BT.709 RGB before any video layers run. The preview uses the same conversion before and after indexing. The VapourSynth job sends limited-range YUV to the encoder with BT.709 primaries, transfer and matrix. Colors outside the BT.709 gamut can clip. Remuxing alone keeps the original XYZ video.
- If an XYZ source looks green or cyan, try [Preserve Colors → DCP correction](vs-filters.md#dcp-correction) as the first video layer. It can adapt cinema white to D65 from the original XYZ samples. The standard conversion assumes D65 and stays the same for existing recipes.
- If a model changes the colors, put [Preserve Colors](vs-filters.md#preserve-colors) directly below it. Chroma only, Color and brightness, and Color matching use the input to that model, including any earlier DCP correction.

## Timing, shape and size

**Variable frame rates.** Some phone and screen recordings change frame rate during playback. VapourSynth sends frames to FFmpeg through a Y4M pipe at a single rate. As a result, audio and subtitles can drift out of sync. Trims also use one rate to turn frame numbers into times, even with FFmpeg alone.

Before a job that uses video layers or a trim, Amberkit samples presentation timestamps from the selected video stream with ffprobe. It checks up to 256 packets at the start and, for longer files, near the middle and near the end. It accounts for frame reordering and one tick of rounding in the file's clock. Sampling can miss changes elsewhere. Amberkit reuses the result until the file size or modification time changes.

**Start** and **Run again** warn if the timing varies or cannot be checked. Amberkit leaves the export settings as you chose them. To avoid the risk, use a copy converted to a constant frame rate first. For a full-length export without video layers, FFmpeg can use the original timestamps directly. You can reset a remembered answer under **Settings > Prompts > A variable frame rate could affect sync or trimming**.

- **Start offset.** VapourSynth hands over frames starting at 0. When the source's video starts after its audio (common in TS and M2TS captures), the piped video is moved by the same amount (`-itsoffset`), so the copied audio stays in sync.
- **Pixel shape.** The pipe carries no pixel shape, so a source with non-square pixels (a 720×480 DVD meant to be seen at 16:9) gets its display shape back with `-aspect`.
- **Rotation.** Phone videos stored sideways with a rotation flag are decoded upright, and are measured that way: the engine is built for the upright size.
- **Even sizes.** The encoder needs an even width and height. A result that would be odd (a 1× or 3× model on an odd-sized source) is refused before the job starts.
- **Interlaced sources** run, with a warning that models expect whole frames, unless a Deinterlace layer is above the model.
- **Filters that resize or crop** are measured before each job (see [VS filters](vs-filters.md)), so engines and the output check use the size the filters give. After a Resize or Crop, pixels are taken to be square.
- **Length and frame count.** A source's length comes from its video stream, then the container. Matroska files also carry a frame count written by the muxer (MakeMKV, mkvmerge). A file cut out of a longer one with `ffmpeg -c copy` keeps the original's count unchanged, so when the count disagrees with the length by more than 1%, it and the file's other statistics (such as subtitle line counts) are ignored, and the frame count is worked out from the length and frame rate. `mkvpropedit --add-track-statistics-tags` rewrites the statistics for the file as it is.
- **Trims.** A trim set in the preview opens every input at the first kept frame and stops at the last (`-ss` and `-to` before each `-i`), so the video, audio, subtitles and chapters are cut together; on the VapourSynth route the script also keeps just those frames (`clip[first:last + 1]`). The output check expects the trimmed length. See [The preview](preview.md#trim).

### HDR

HDR files always keep their color tags (PQ or HLG, BT.2020). With **Keep HDR** on in Encode (the default), an HDR10 source's mastering display and content light level metadata goes into the encode too, written the way each encoder takes it:

| Encoder | How |
| --- | --- |
| HEVC (x265) | `-x265-params hdr10=1:repeat-headers=1:master-display=…:max-cll=…` |
| AV1 (SVT-AV1) | `-svtav1-params enable-hdr=1:mastering-display=…:content-light=…` |
| NVENC, FFV1 | color tags only: they cannot write the metadata |

`encoders.toml` says which encoders can encode HDR at all (`hdr`) and how they write the metadata (`hdr_meta`). The metadata is read from the source's stream, or from its first frame where most files keep it.

Amberkit says before the job starts (rule 8) when something will be lost: Keep HDR switched off, an encoder that cannot encode HDR (H.264) or cannot write the metadata (NVENC), an 8-bit encode (banding), Advanced arguments without mastering metadata, and Dolby Vision or HDR10+ dynamic metadata, which is always dropped for now. Running a model on an HDR picture is experimental: models are trained on standard-range pictures.

## Keeping audio next to its video

A video file stores its streams interleaved: a moment's audio sits near that moment's picture. Players seek by jumping to a video keyframe and reading on from there. If the audio was written far ahead of its video, the audio for that moment has already gone by, and the sound cuts out after every jump until it catches up, or for good.

This happens easily when the picture arrives slowly (from a model at 13 fps, or a slow encoder) while the audio is copied straight from the source: by default FFmpeg lets copied audio run up to 10 seconds ahead. So every job:

- reads the source three times, as separate inputs: once for the picture, once for audio (with timestamps regenerated), once for subtitles, fonts and chapters, so a long gap between subtitles cannot hold the audio back;
- tells FFmpeg to keep streams within one second of each other (`-max_interleave_delta 1000000`).

When audio is converted in Tracks, the muxer instead allows up to thirty seconds (`-max_interleave_delta 30000000`). With the one-second limit, encoded audio gets written up to ~13 seconds ahead while the video encoder empties its lookahead (SVT-AV1 holds back several seconds of frames). Copied audio doesn't have this problem, because FFmpeg holds it back until the video catches up. Allowing 30 seconds covers slow encoder lookaheads so audio and video are written in time order, without using `0` (unlimited), which would stall writing to disk forever whenever a sparse subtitle track ends early in the file and buffer the rest of the episode in memory.

This is the method Dino Compile's compile step uses, which is known to give files that seek correctly. As a check, every output is read through before it is saved: if its audio is stored more than 3 seconds ahead of the video, the job fails with that reason and the file is kept as `.partial` instead of being saved.

## Outputs

- By default, outputs go in a folder called `Amberkit` beside each source, named like the source. The recipe's **Output** part, and Settings > General > Default output folder, change the folder; Settings > Defaults > Output naming pattern changes the name.
- Amberkit writes a `.partial` file first. When FFmpeg finishes, Amberkit checks that the file opens, the picture has the planned size (unless Advanced mode filters can change it), the selected tracks, attachments and chapters are present, and the audio is stored close to the video. It also checks the video length against the source or the planned length for a trim or filter. The tolerance is 1% or one second, whichever is greater. Amberkit renames the file only after it passes. A failed check leaves the `.partial` file for inspection.
- A subtitle or audio track can end after the last picture. When the video track has no duration of its own, Amberkit asks ffprobe for video timestamps near the end of the file. It uses the end of the last picture to estimate the frame count and check the output. If those timestamps are unavailable, Amberkit falls back to the file duration. The original estimates still identify earlier exports so Amberkit can reuse them.
- If the output already exists, Amberkit asks whether to skip the job, replace the file, or keep both (the new file gets ` (2)` in its name). Settings > Defaults > When an output already exists, or the remembered answer in Settings > Prompts, answers it for you.
- Settings > Defaults > **Keep the source's modified time on outputs** gives each finished file its source's date and time.

### MKV, MP4 and video only

The recipe's **Output** part chooses the container:

- **MKV** (default) keeps embedded cover art as attachments.
- **MP4** plays on more devices, but cannot hold fonts, picture-based subtitles (PGS, VobSub), or some audio formats (TrueHD, PCM, Vorbis). Those tracks are left out, and Amberkit says which before the job starts. Text subtitles become MP4's own (`mov_text`), so ASS styling is lost. The file is written with `-movflags +faststart` so it starts playing before it has fully downloaded.
- **Video only** leaves out audio, subtitles, fonts, chapters, and cover art.

The output check expects exactly what was kept.

## Tracks

Every audio track, subtitle, attachment and chapter, and the file's title and tags, are copied across unchanged, except the tracks unchecked in Tracks, which are left out, and audio tracks given a format in Tracks, which are converted (`-c:a:1 libopus -b:a:1 320k` for the second audio track of the output; the others get `-c:a:0 copy` and so on; see [Tracks: Converting audio](../guides/tracks.md#converting-audio)) (each kept track is mapped by its number, `-map 1:a:0`; unchecked fonts drop non-image attachments, unchecked chapters write `-map_chapters -1`). For an MKV output, MP4's text subtitles (`mov_text`), which Matroska cannot hold, are converted to SRT, keeping their text and timing. Switching off the recipe's **Tracks** part keeps every track as the source has it; switching off **Metadata** keeps the source's names and titles. Each is independent of the other.

### Embedded cover art

FFmpeg often exposes embedded images as video streams marked `attached_pic`. Amberkit excludes them when choosing the main video. To preserve them in MKV, the worker copies each image packet without re-encoding and attaches it with its image type and a cover filename such as `cover.jpg`. This works independently of trims. The job report shows both commands. The queue removes the temporary images when the worker stops and checks the number of pictures before accepting the output. Images already stored as ordinary attachments are mapped directly.

Amberkit warns before leaving out unsupported pictures or exporting selected artwork to MP4. FFmpeg omits the artwork when writing the custom MP4 tags Amberkit uses to identify existing outputs.

## Live performance

Every file export that runs FFmpeg reads its output frame count from `-progress pipe:1`. On the VapourSynth route a separate reader drains this stream while the worker writes Y4M frames to FFmpeg. The queue calculates progress and time remaining from FFmpeg’s output count. The worker samples counters about twice a second and calculates recent rates over ten seconds. The report keeps up to 60 seconds of output speed. The overall average includes job setup and, for a completed encode, output verification.

The worker times each frame from its first write to its delivery callback. It subtracts the fastest transfer seen so far to estimate extra time waiting for FFmpeg. The estimate includes scheduling delays and downstream work such as muxing and disk I/O. It cannot isolate a model or encoder. Both stages can report almost the same fps even when one often waits for the other.

After at least three seconds, eight delivered frames, and the first FFmpeg output, two consecutive samples must agree on a diagnosis. At least 30% estimated wait suggests FFmpeg is limiting throughput. At most 10% wait and less than 35% of processing time spent writing suggest processing is limiting throughput. Other readings are classified as balanced. Once VS finishes, the remaining time counts toward FFmpeg alone. The final diagnosis uses the full period of frame delivery and is omitted if the job never cleared warmup.

The sampling thread reads system CPU activity with `psutil` and the first NVIDIA GPU’s activity and memory with `nvidia-ml-py` through the driver’s NVML library. Unavailable readings are excluded from each counter’s average. No separate monitoring program is required. The job report is kept in memory with the queue.

## The encoder benchmark

The live report estimates which stage holds up the current job. Benchmarks measure each component on its own. A model's speed is measured by its own benchmark (see [Models and engines](models-and-engines.md#benchmark-deleting-and-clearing-engines)); the encoder benchmark measures the other side. It is opened by right-clicking the Encode card (`frontend/src/components/EncodeBenchmarkDialog.tsx`), and the work is in `core/encode_bench.py` and the worker's `encode_benchmark` step.

- **What it encodes.** About 5 seconds from the middle of the selected file, at the size and in the format FFmpeg would be handed in a job (after the model and any resizing, before a `-vf` in the arguments, which it applies as a job would). The frames are real pictures, since a test pattern encodes unrealistically fast, enlarged with a plain Bicubic resize: the model and VS filters are left out. Large pictures get fewer frames (100 at 4K, never fewer than 48), because the frames are written to disk first.
- **What is timed.** The frames are made first, into `frames.y4m` in the job's folder (it checks there is room), then FFmpeg encodes them with the recipe's video arguments into a throwaway MKV, reporting with `-progress`. Only FFmpeg is timed, from the first progress report past a tenth of the frames, so an encoder's slow start (reading ahead, starting threads) does not count against it. The CPU time FFmpeg used gives the threads it kept busy on average. Both files are deleted afterward, also when the benchmark is canceled or fails.
- **Where it runs.** In the queue, like a model benchmark, so it never competes with an export. Its details in the queue show the script that makes the frames and the FFmpeg command that is timed, and **Run again** queues it again.
- **What is kept.** Results go in `encode-benchmarks.json` in Amberkit's data folder, one per encoder arguments, size and format, so the popup shows the last result for the settings open now (with the file and date it was measured on).
- **The verdict.** With every model in the recipe benchmarked at the size it runs at, the popup says which side is slower. VS filters are not part of either figure: those on the CPU share it with the encoder during a job, so a job using them can run slower than both. Encoding speed also depends on the picture; dark, grainy scenes are slower to encode than clean ones.

## Canceling and closing

Canceling a job ends its worker and FFmpeg, and deletes the unfinished `.partial` file. On Linux the worker is asked to stop and is killed outright after 5 seconds if it has not. On Windows, where a file still open cannot be deleted, Amberkit retries for a few seconds and says so if the file is left behind. Canceling while the output is being checked cancels the job too. If Amberkit itself crashes or is killed, its running worker notices and stops with it, so nothing keeps the GPU busy in the background. Closing Amberkit while a job runs asks first, in Amberkit's own dialog (**Keep working** or **Stop it and close**), then does the same. Jobs still waiting in the queue are not kept.

## Job files

Each job writes a folder with its script (`job.vpy`), its plan (`job.json`) and the worker's log (`worker.log`), in Amberkit's data folder under `jobs`, or in Settings > Storage > Temporary folder. Job folders older than Settings > Storage > Keep job logs for (7 days unless changed) are removed when Amberkit starts.
