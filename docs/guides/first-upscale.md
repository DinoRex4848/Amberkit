# Your first upscale

From a folder of videos to finished, upscaled files.

## Before you start

- Amberkit is set up ([development setup](../developer/setup.md)) and FFmpeg is installed.
- You have an NVIDIA GPU, and the line at the bottom of the recipe shows its name and the TensorRT version. If it shows a problem instead, it says what to do.
- You have an upscaling model: an `.onnx` file, or the `.pth` / `.safetensors` weights from training, which Amberkit converts.

## 1. Open the folder

Press **Open folder** (Ctrl+O) and choose the folder. Amberkit lists the videos on the left in episode order and checks the box next to each readable file. Hover over a file to see its size, frame rate, and length. HDR files have an HDR badge. If ffprobe can’t read a file, Amberkit leaves it unchecked and explains why.

To add single files instead, use **Add files or a folder** at the bottom of the list. Amberkit reopens the last folder the next time it starts (Settings > General > When Amberkit opens).

## 2. Choose the model

The recipe on the right starts with a **Model** layer, **Recover Detail**, and an AV1 encode. Click the Model layer to open it, then pick a model from the list, or press **+** to add one. An `.onnx` file is copied into your models folder. A `.pth` or `.safetensors` file is converted to ONNX first: the conversion shows in the queue, takes a few seconds, and the new model is picked for you when it is done. Either way it is there next time.

Under the model picker, a line shows whether the model's engine is ready for the selected file's size. If it is not, it is built automatically before the first job, or press **Build now** to build it while you set up the rest.

## 3. Adjust the recipe

- **Recover Detail**: 20 is a light touch. 0 switches it off. See [Recover Detail](../how-it-works/recover-detail.md).
- **Encode**: click it to choose the encoder, quality and speed. The FFmpeg arguments it will use are shown underneath.
- **Output**: click it to choose where finished files go. By default they go in an `Amberkit` folder beside the sources.

## 4. Start

Check the boxes next to the files you want to process and press **Start**. Amberkit asks for your input when needed.

- If a file can’t run, Amberkit explains why.
- If a job would drop something like HDR metadata, Amberkit warns you.
- If an output already exists, you can skip it, replace it, or keep both files.
- If a model needs an engine, Amberkit tells you before building it.

Check **Remember my answers** to save your choices. You can change them later in Settings > Prompts.

## 5. Watch the queue

The queue below the preview shows each job with its speed, averaged over the last 10 seconds, and time left. The first job for a model at a new picture size is preceded by an **engine build**, which takes from seconds to a few minutes and happens once.

- The **Log** tab lists what happened.
- The **Report** tab shows where each output went, and the exact VapourSynth script and FFmpeg command it ran. Double-click a job to open its report.
- Right-click a job to cancel it, open its output folder, or see its script and commands.

When a job finishes, its output has been checked and renamed into place, and the file shows **Done**. Pressing Start again is safe: a file whose output is up to date is skipped, and a file you changed since (its name, title or tracks) is updated the lightest way, without making its picture again unless the picture's settings changed. See [Existing outputs](../how-it-works/existing-outputs.md). (**Run again** in the queue repeats a job exactly as it was queued, with its old recipe and names.)

## What is carried across

Every audio track, subtitle, font attachment and chapter, and the file's title, are copied unchanged unless the recipe's Tracks or Metadata part is on: see [Tracks](tracks.md) and [Metadata](metadata.md).

## How fast is it?

The model sets the pace. On an RTX 4080 Super, a PLKSR Mini model takes 1080p to 4K at about 13 fps, so a 24-minute episode takes around 45 minutes, plus the encode if it is slower than that.
