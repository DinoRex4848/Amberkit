# VS filters

A **VS filter** is a saved piece of VapourSynth script that works on the picture as it passes through a video layer. Amberkit ships ten. Your own use the same file format, so anything Amberkit ships can also be made by hand (rule 6).

## The built-in filters

| Filter | Category | What it does | Plugin |
| --- | --- | --- | --- |
| Deinterlace | Fix | Interlaced video (TV, DVD) to whole frames, same frame rate. Put it first. | bwdif |
| Crop | Size | Trims edges. Values are rounded down to what the color layout allows (even numbers for 4:2:0). The [preview](preview.md#comparing-a-cropped-picture) lines up both views using those edges. | built in |
| Resize | Size | A new size; 0 for width or height keeps the shape. Spline36, Lanczos, Bicubic, Bilinear or Nearest. | built in |
| Denoise (Light) | Denoise | Gentle non-local means denoise on the graphics card. | knlm (KNLMeansCL, OpenCL) |
| Denoise (Strong) | Denoise | The same over neighboring frames, for grainy sources. | knlm |
| Deband | Clean up | Smooths banding in gradients, leaving edges alone. | built in |
| Deep Clean | Clean up | A thorough cleanup for compressed Blu-ray and web sources. See below. | vsjetpack (optional extra) |
| Sharpen | Detail | Contrast Adaptive Sharpening. | cas |
| Grain | Detail | Fine grain that changes every frame. | akarin |
| Preserve Colors | Color | Restores color after a model or corrects cinema white on 12-bit XYZ sources. | built in |

The plugins are installed with Amberkit's runtime (`pyproject.toml`, the `runtime` extra), at exact versions (rule 11). Deep Clean's are the exception: they come in the optional `vsjetpack` extra (below). A filter whose plugin is missing is refused before the job starts, naming the plugin.

A filter at 0 (Denoise strength, Sharpen sharpness, Deband threshold, Grain amount, Preserve Colors strength) is left out of the job entirely (rule 7).

### Preserve Colors

Choose **Add layer → Color → Preserve Colors**. For a Blu-ray or other source whose colors shift during upscaling, put it directly below **Model**. The first three modes use the picture that went into the most recent model, including any earlier crop or corrections. Keep them above any further Crop or Resize so the frames still line up.

| Mode | When to use it | What changes |
| --- | --- | --- |
| **Chroma only** (default) | The colors shifted but the brightness looks right. | Restores the input color channels, scaled to the new size. Keeps the result's brightness channel (luma) intact. |
| **Color and brightness** | Some areas look washed out, too dark or tinted. | Compares small versions of both pictures and adds the smooth differences back to the result, preserving fine detail. |
| **Color matching** | Overall contrast or saturation changed. | Adjusts each frame using the average and spread of each brightness and color channel. Limits contrast gain to 0.5–2× and adjusts only the average in nearly flat channels. |
| **DCP correction** | A 12-bit cinema XYZ source has a green or cyan cast. | Adapts cinema white to display white. Put this mode first, even above Crop. It works without a model. |

**Strength** ranges from 0 (skip the layer) to 100 (full effect). Compare the same frame in **Result** with the layer on and off. Check several scenes for color shifts over time, especially with Color matching. These controls change the encoded picture. Player settings and displays can still affect how it looks. None of the modes performs HDR tone mapping.

#### DCP correction

By default **Source** shows Amberkit's standard XYZ conversion so you can see what the correction changes. Turn on **Correct source preview** to judge the upscale with the same DCP correction on both sides. **Corrected Source** uses this layer's Strength and Color only settings before the model and later filters. The switch is saved with the recipe and affects the preview and copied source frames. It leaves exports and existing output matches unchanged.

- Start at **Strength 100** with **Color only** off. This adapts DCI white to D65 and adjusts midtones for a display gamma of 2.2. Reduce the strength if whites look pink.
- Turn **Color only** on to keep the brightness (BT.709 luma) of the standard conversion and use the corrected color channels. Very saturated colors can still clip when converted back to RGB.
- Leave this layer off for a source that already looks neutral. A cinema file can use a different white point, and players can interpret the same file differently.

This mode reads the original 12-bit XYZ samples, decodes SMPTE ST 428 to linear light, then applies a Bradford white point adaptation and converts to BT.709 RGB. It cannot recover the original XYZ channels from an already encoded YUV file.

If the model also shifts colors, add Preserve Colors twice. A typical order is **Preserve Colors (DCP correction) → Crop → Model → Preserve Colors (Chroma only)**. The second layer uses the corrected, cropped picture as its reference.

### Deep Clean

Several cleanup steps in one layer, built on [vsjetpack](https://github.com/Jaded-Encoding-Thaumaturgy/vs-jetpack). It is slower than the other filters, and much better on compression noise (the "mosquito" noise around lines and in flat areas). Put it above any model layer. The steps run in this order, each only when its setting asks for it:

1. **Descale**: undoes the studio's upscale to its native height with the chosen kernel, then enlarges again with NNEDI3. Only the brightness is redone, and the picture keeps its size. Off at 0; use it only once you know the native height and kernel, as wrong values make the picture worse.
2. **Denoise**: MVTools degrain (averaging the same object across neighboring frames), then BM3D or DFTTest on the fine noise. BM3D runs on an NVIDIA card through vszipcu when it can, otherwise on the CPU. Try DFTTest if BM3D makes backgrounds look waxy: it is light on shapes and shading and strongest on the finest detail.
3. **Dehalo**: removes bright rings around lines.
4. **Anti-alias**: smooths jagged lines with NNEDI3 and EEDI3, near lines only.
5. **Deband**: smooths banding in flat areas, protecting lines and detail with a mask.

**Denoise** (a slider from 0 to 10) sets the degrain, BM3D and DFTTest strengths and the deband threshold together: 3 is light, 6 medium, 9 strong, and values between blend the two nearest. Frames averaged on each side go from 1 to 2 at 4.5. Start at 3. At 0 only the denoise is left out; the deband and any other steps that are on still run, so switch the layer off to skip it entirely. (Version 1 of the filter had four fixed choices, Off, Light, Medium and Strong, which are 0, 3, 6 and 9 on the slider.) Dehalo, Anti-alias and Descale are off by default; they mostly help animation.

Deep Clean needs vsjetpack and about 17 plugin packages (around 150 MB), in the optional `vsjetpack` extra in `pyproject.toml`, at exact versions. The development setup installs it. Without it, a job with Deep Clean is refused before it starts, naming the missing plugin (`mvu`, `vszip`, `dfttest2_cpu`). vsjetpack needs Python 3.13.

## Using them

- **Add layer** in the recipe lists Model, Recover Detail, every filter by category, and **Custom script**.
- Click a filter layer to change its settings in place. **Double-click** it, or press **Edit script**, to open its script in the middle.
- In the Library's **VS Filters** tab, double-click a filter to add it to the recipe of the selected file's group.

Layers run in the order shown, so a Deinterlace goes above a model, and Grain usually goes last.

## The script editor

The script receives the picture as `clip` and leaves its result in `clip`. Each setting is a variable of the same name. Scripts can use `core`, `vs`, `original` (the source picture after decoding and any cinema color conversion), and `before` (the float YUV picture right before the last Model layer, or `None` when no model ran above). For 12-bit cinema XYZ sources, `source_xyz` holds the unconverted X, Y and Z samples in three RGB36 planes with the same trim as `original`. For other sources it is `None`.

- **Test** runs the recipe's filters, up to and including this one, on a few frames cut from the middle of the selected file, and renders the middle one. Cutting them out with FFmpeg is quick; opening the whole file would mean indexing all of it first. Test checks that the script runs and what it gives back; to see the picture, close the editor (×): the preview shows the result of the whole recipe. It reports the size and format the filter gives, or the mistake, with the line it is on marked in red. Models above the filter are stood in for by a plain enlargement, so testing is quick and needs no engine.
- **Settings on the layer** are the sliders, switches and lists the layer shows. Each has a name used in the script, a label, and a range or list of choices.
- **How it runs**:
  - *Picture it receives*: as it is, or 16-bit YUV, which most filters expect. An RGB picture becomes 4:4:4 YUV.
  - *Picture it gives back*: whatever the script leaves in `clip`, in any format; the next layer, or the encoder, converts it as it needs. After a **Test**, its size and format are shown.
  - *Keeps the picture size*: off for a script that resizes or crops. Amberkit then works out the size it gives before each job, by running the filters on a blank picture of the source's shape, so a model after it gets an engine of the right size.
  - *Switched off at 0 by*: the setting that leaves the layer out at 0.
  - *Needs plugins*: VapourSynth plugin namespaces (`knlm`, `cas`), checked before a job.

A setting's name must be a Python identifier made of letters, digits and `_`. It cannot start with a digit or use a Python keyword (`lambda`, `if` …) or one of `clip`, `core`, `vs`, `before`, `original` or `source_xyz`. A name that cannot be used is outlined in red, and a job will not start with it. Renaming a setting keeps *Switched off at 0 by* pointing at it. The choices of a list and the plugins in *Needs plugins* are read when you leave the box, so commas can be typed freely.

Before every job with a filter, Amberkit runs the filters on a blank picture of the source's shape (a fraction of a second), so it knows the size, length and frame rate they give even when *Keeps the picture size* is on. If a filter changes the number of frames or the frame rate, it warns before the job starts: the copied audio and subtitles would no longer line up. If you start anyway, the output is checked against the new length.

**Recover Detail** mixes in the picture from before the model, so it must sit above any layer that crops or resizes after the model; a job with it below one does not start. A filter between the model and Recover Detail may change the picture's format (to 16-bit, say): Recover Detail converts the earlier picture to match.

## Copies, saving and versions

A recipe keeps its **own copy** of each filter’s script and settings, along with the filter’s name and version. Editing a layer’s script changes only that recipe.

Older recipes with the original **DCP Color** filter open in **Preserve Colors → DCP correction**. The layer keeps its position, on/off state, Strength and Color only setting. Amberkit recognizes unchanged built-in scripts and reuses matching outputs. Scripts you edited keep their original text and variable names.

- **Save as a new filter** asks for a name and description and saves the layer as a filter of your own, in `filters` in Amberkit's data folder. It then appears in Add layer and the Library.
- **Save filter** (your own filters only) saves the changes back to the saved filter, as its next version. Built-in filters are read-only: duplicate one in the Library, or save your changes as a new filter.
- When you save a new version and jobs waiting in the queue use that filter, Amberkit asks: *"3 items in your queue use the Denoise (Strong) filter. Want them to use the new version as well?"* Jobs already running are not touched.
- When you open a project whose recipe holds an older copy of a filter you have since changed, Amberkit asks whether to import the new version. Keeping the old one is remembered for that version: the question comes back only if the filter changes again.

Both questions can remember their answer, and are listed in Settings > Prompts.

## File format

```toml
name = "My denoise"
category = "Denoise"
description = "Light spatial denoise for clean sources."
version = 1
requires = ["knlm"]       # VapourSynth plugin namespaces
format = "yuv16"          # "any" (as it is) or "yuv16"
keeps_size = true
bypass = "strength"       # the setting that leaves the layer out at 0

[[settings]]
id = "strength"           # the variable's name in the script
label = "Strength"
kind = "number"           # "number" (slider), "toggle" or "choice" (with options = [{ value, label }])
min = 0
max = 3
step = 0.1
default = 0.6

[script]
code = """
clip = core.knlm.KNLMeansCL(clip, d=1, a=2, h=strength, channels="Y")
"""
```

A filter file may also set `needs_model = true` when its script uses `before` (Amberkit then checks before the job starts that a Model layer sits above it and nothing cropped or resized the picture in between). A built-in file may also have `order` (its place in the list) and `deinterlaces = true` (Amberkit then does not warn about interlaced sources when the filter is above a model).

In a shipped filter's `[script]` section, `crop_origin = ["l", "t"]` names the local variables holding the final left and top offsets in input pixels. The preview uses these offsets and the input and output dimensions to align the source. This applies to exact copies of the shipped script, including older recipes. It leaves the job script unchanged.

For a choice, an option can include `needs_model = true` to require a model only when selected. An option's `help` text replaces the general description on the expanded recipe card. A setting with `show_if = { mode = "dcp" }` appears on the card only when the choice named `mode` has the value `"dcp"`. All listed conditions must match. Hidden settings keep their values. Renaming a choice in the script editor updates its name in these conditions.

A toggle with `preview_source = true` uses the first active layer's output as the comparison source when the toggle is on and visible. Use this on a first-layer color correction that keeps the source's size and format. Preview toggles stay out of the script's arguments and output fingerprint. Other settings are passed to the script even when hidden.

**Imported filters are code.** A filter from someone else runs with your permissions, like any script. Read it in the script editor before using it. Import is in the Library's VS Filters tab.

**Scripts that arrive in a file wait for you.** A recipe or project file can carry its own copies of filter scripts, and a season folder from someone else can hold an `amberkit-project.json`. A script that came in such a file, and is not one of your filters, is not run, measured or tested until you trust it. Its layer says so; open it with **Edit script**, read it, and press **Trust this script**. Until then Start, Show command and Test say which layers are waiting. Scripts you type or change in the script editor are yours and need no trust, and so are your saved filters and the built-in ones. Trusted scripts are remembered (by a fingerprint of their text, in `state.json` in Amberkit's data folder), so the same script is never asked about twice.

**A missing filter.** A recipe whose layer names a filter you do not have (a starter recipe shared without its filter) shows the layer with an error, and jobs do not start until you import the filter or remove the layer. The recipe keeps the filter's name, so the layer works once the filter is installed.

## In the job script

Each filter layer becomes a function of its own in the job's `.vpy` file, so one layer's variables never leak into the next:

```python
# VS filter: Deband (version 1)
clip = to_16bit(clip, matrix='709')
def layer_2(clip, threshold=2, radius=12):
    r = int(radius)
    ...
    return clip
clip = layer_2(clip)
```
