# Amberkit documentation

Written as development goes: each milestone adds the pages for what it built.

## Using Amberkit

- [Finding your way around](guides/interface.md): selecting files, right-click menus, comparing before and after, Settings
- [Your first upscale](guides/first-upscale.md): from a folder of videos to finished files
- [Tracks](guides/tracks.md): choosing, ordering, naming and flagging audio and subtitle tracks
- [Metadata](guides/metadata.md): output names and titles, renaming many episodes at once, title lookup
- [Bringing your own model](guides/your-own-model.md): the catalog, weights from training, ONNX files, engines
- [Adding a colour theme](guides/themes.md)

## How it works

- [The video pipeline](how-it-works/video-pipeline.md): routes, colour, outputs, what is carried across
- [Models and engines](how-it-works/models-and-engines.md): adding models, engine builds, precision
- [Recover Detail](how-it-works/recover-detail.md)
- [VS filters](how-it-works/vs-filters.md): the built-in filters, the script editor, saving your own
- [Recipes, profiles and project files](how-it-works/recipes.md): saving and sharing recipes, what a project remembers
- [The preview](how-it-works/preview.md): where frames come from, background indexing, trims
- [Existing outputs and the fingerprint](how-it-works/existing-outputs.md): renaming or retagging finished files without making the picture again

More arrives with each feature: getting started, use cases, reference and troubleshooting.

## Developing Amberkit

- [Development setup](developer/setup.md): Linux and Windows
- [Architecture overview](developer/architecture.md): how the pieces fit together
- [Design language](design-language.md): colour tokens, type, controls, layout
- [What's left](developer/roadmap.md): the work remaining before and for the release
- [Follow-ups](developer/follow-ups.md): known gaps to settle in later milestones

## Status

| Milestone | State |
| --- | --- |
| 0. App shell: window, local server, both themes, the Work view with placeholder data, Settings with Appearance working | Done |
| 1. First working path: model upscale plus encode, from a live queue | Done |
| 2. Recipes and routes: saved recipes and projects, VS filters and the script editor, groups, MP4, Keep HDR | Done |
| 3. Preview: real frames, before/after, scrub bar, trim, background indexing | Being tested |
| 4. Tracks & names | Not started |
| 5. Models | Not started |
| 6. Install and public release | Not started |
