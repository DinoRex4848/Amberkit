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
        → the model's TensorRT engine, one frame at a time
        → back to YUV (32-bit float, kept between layers)
  → Recover Detail, if it is on
  → to 4:2:0 YUV at the encoder's bit depth, with error-diffusion dithering
  → piped to FFmpeg as Y4M
  → FFmpeg: encode, and copy audio, subtitles, fonts, chapters and file tags from the source
  → written as <name>.partial.mkv
  → checked, then renamed to <name>.mkv
```

The script is a plain `.vpy` file. The **Report** tab shows it, with the FFmpeg command and the job folder it was written to (rule 2). It can be run by hand with `vspipe` from Amberkit's environment.

## Colour

- The source's colour matrix decides how YUV becomes RGB for the model and back again. A file with no matrix tag is treated as BT.709 when it is 720 lines or taller, and BT.601 below that.
- Limited and full range are honoured on the way in and on the way out.
- The output carries the source's colour primaries, transfer and matrix tags, so players show it the same way.
- An RGB source (such as a screen recording) becomes BT.709 YUV.

### HDR

HDR files keep their colour tags (PQ or HLG, BT.2020), but in milestone 1 the mastering-display and light-level metadata is not passed to the encoder yet, and Dolby Vision and HDR10+ dynamic metadata is dropped. Amberkit says so before the job starts (rule 8). Running a model on an HDR picture is experimental: models are trained on standard-range pictures.

## Keeping audio next to its video

A video file stores its streams interleaved: a moment's audio sits near that moment's picture. Players seek by jumping to a video keyframe and reading on from there. If the audio was written far ahead of its video, the audio for that moment has already gone by, and the sound cuts out after every jump until it catches up, or for good.

This happens easily when the picture arrives slowly (from a model at 13 fps, or a slow encoder) while the audio is copied straight from the source: by default FFmpeg lets copied audio run up to 10 seconds ahead. So every job:

- reads the source three times, as separate inputs: once for the picture, once for audio (with timestamps regenerated), once for subtitles, fonts and chapters, so a long gap between subtitles cannot hold the audio back;
- tells FFmpeg to keep streams within one second of each other (`-max_interleave_delta 1000000`).

This is the method Dino Compile's compile step uses, which is known to give files that seek correctly. As a check, every output is read through before it is saved: if its audio is stored more than 3 seconds ahead of the video, the job fails with that reason and the file is kept as `.partial` instead of being saved.

## Outputs

- By default, outputs go in a folder called `Amberkit` beside each source, named like the source. The recipe's **Output** part, and Settings > General > Default output folder, change the folder; Settings > Defaults > Output naming pattern changes the name.
- Everything is written as `.partial` first. When FFmpeg finishes, Amberkit checks the file can be read, that its length matches the source, and that its audio is stored close to its video (above), then renames it into place. A file that fails the check is kept as `.partial` so you can look at it; the source is never touched (rule 9).
- If the output already exists, Amberkit asks whether to skip the job, replace the file, or keep both (the new file gets ` (2)` in its name). Settings > Defaults > When an output already exists, or the remembered answer in Settings > Prompts, answers it for you.

## Tracks

In milestone 1, every audio track, subtitle, attachment and chapter, and the file's title and tags, are copied across unchanged. Choosing tracks, their order and names arrives with Tracks & names in milestone 4.

## Cancelling and closing

Cancelling a job ends its worker and FFmpeg, and deletes the unfinished `.partial` file. Closing Amberkit while a job runs asks first, in Amberkit's own dialog (**Keep working** or **Stop it and close**), then does the same. Jobs still waiting in the queue are not kept.

## Job files

Each job writes a folder with its script (`job.vpy`), its plan (`job.json`) and the worker's log (`worker.log`), in Amberkit's data folder under `jobs`, or in Settings > Storage > Temporary folder. Job folders older than a week are removed when Amberkit starts.
