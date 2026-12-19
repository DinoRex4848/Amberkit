export type Tokens = Record<string, string>;

export interface Theme {
  id: string;
  name: string;
  description: string;
  tokens: Tokens;
  builtin: boolean;
}

export interface Option {
  value: string;
  label: string;
}

export type SettingKind =
  | "choice" | "theme" | "toggle" | "number" | "text" | "folder" | "secret" | "shortcuts" | "prompts" | "recipe";

export interface Setting {
  id: string;
  key: string;
  label: string;
  kind: SettingKind;
  default: unknown;
  options?: Option[];
  min?: number;
  max?: number;
  step?: number;
  unit?: string;
  help: string;
  wired: boolean;
}

export interface Category {
  id: string;
  label: string;
  icon: string;
  setting: Setting[];
}

export interface Shortcut {
  id: string;
  label: string;
  keys: string;
  group: string;
}

export interface PromptDef {
  id: string;
  label: string;
  example: string;
  answers: Option[];
  /** Amberkit already asks this question. */
  wired?: boolean;
}

export interface Schema {
  categories: Category[];
  shortcuts: Shortcut[];
  prompts: PromptDef[];
}

export type Values = Record<string, unknown>;

export type Kind = "video" | "encode" | "tracks";

export interface LayerSetting {
  id: string;
  label: string;
  /** "number" (a slider, the default), "toggle", or "choice" (one of `options`). */
  kind?: "number" | "toggle" | "choice";
  min: number;
  max: number;
  step: number;
  value: number | boolean | string;
  options?: (Option & { help?: string; needs_model?: boolean })[];
  show_if?: Record<string, string>;
  /** Only controls which picture the preview shows as Source. */
  preview_source?: boolean;
  help?: string;
}

export interface Layer {
  id: string;
  type: string;
  title: string;
  summary: string;
  enabled: boolean;
  settings: LayerSetting[];
  help: string;
  /** Model layers: the chosen model's id. */
  model?: string;
  /** VS filter layers: a copy of the filter, and which saved filter (and version) it came from. */
  filter?: string;
  version?: number;
  declined?: number;
  category?: string;
  code?: string;
  requires?: string[];
  /** What the picture is given to the script as: "any" (as it is) or "yuv16" (16-bit YUV). */
  format?: "any" | "yuv16";
  keeps_size?: boolean;
  /** The setting that switches the filter off at 0. */
  bypass?: string;
  deinterlaces?: boolean;
  /** The filter reads ``before`` (the picture before the last Model layer), so it needs a Model above it. */
  needs_model?: boolean;
  /** The script came in a project or recipe file and has not been trusted on this computer yet. */
  untrusted?: boolean;
  /** The layer names a VS filter that is not installed. */
  missing?: boolean;
}

/** A saved VS filter, with the layer it gives. */
export interface FilterEntry {
  id: string;
  name: string;
  description: string;
  builtin: boolean;
  category: string;
  version: number;
  layer: Layer;
}

/** A filter layer whose saved filter has a newer version (prompt "filter_updated"). */
export interface FilterUpdate {
  group: string;
  layer: string;
  filter: string;
  name: string;
  version: number;
}

/** What testing a VS filter on the selected file found. */
export interface FilterTest {
  ok: boolean;
  message?: string;
  layer?: string;
  line?: number;
  width?: number;
  height?: number;
  frames?: number;
  format?: string;
  frame?: number;
}

export interface Model {
  id: string;
  name: string;
  file: string;
  scale: number;
  precision: "fp16" | "fp32";
  islands: string;
  /** The user's own words about it; "" when there are none. */
  description?: string;
  arch?: string;
  /** Engines already built for this model on this computer. */
  engines?: { width: number; height: number; precision: string; gpu: string; usable?: boolean; fps?: number | null; dynamic?: boolean; benchmarks?: Record<string, number>; built_as?: string }[];
  /** Who made it and its license, when its model.toml says (catalog downloads). */
  author?: string;
  licence?: string;
  /** Links from its model.toml (https only), and where its .onnx file is. */
  licence_url?: string;
  page?: string;
  source_url?: string;
  path?: string;
  multiple_of?: number;
}

export interface ModelsInfo {
  models: Model[];
  problems: string[];
  folder: string;
}

export interface Encoder {
  id: string;
  label: string;
  ffmpeg: string;
  quality_flag: string;
  quality_min: number;
  quality_max: number;
  quality_default: number;
  quality_hint: string;
  preset_flag: string;
  presets: string[];
  preset_default: string;
  depths: number[];
  depth_default: number;
  tunes: string[];
  bitrate: boolean;
  hdr: boolean;
}

export interface EncodeSimple {
  encoder: string;
  rate: "quality" | "bitrate";
  quality: number;
  bitrate: number;
  preset: string;
  depth: number;
  tune: string;
  keep_hdr: boolean;
}

export interface EncodePart {
  enabled: boolean;
  title: string;
  summary: string;
  mode: "simple" | "advanced";
  simple: EncodeSimple;
  advanced: string;
}

export interface ArgProblem {
  token: string;
  message: string;
  level: "error" | "warn";
}

export interface Recipe {
  name: string;
  description?: string;
  /** The saved recipe this one was loaded from, if any. */
  source?: { id: string; builtin: boolean };
  video: { enabled: boolean; layers: Layer[] };
  /** Which audio and subtitle tracks go in, in what order, named and flagged how. Off: the source's, as they are. */
  tracks: { enabled: boolean };
  encode: EncodePart;
  /** Output names and titles. Off: the source's. */
  metadata: { enabled: boolean };
  /** ``in_place``: change the files themselves (names and flags only) instead of writing new ones. */
  output: { container: string; folder: string; video_only: boolean; in_place?: boolean };
}

export interface Group {
  id: string;
  kind: Kind;
  recipe: Recipe;
}

export type SourceStatus = "done" | "running" | "queued" | "idle" | "failed";

export interface Source {
  id: string;
  name: string;
  ticked: boolean;
  status: SourceStatus;
  progress: number;
  badges: string[];
  group: string;
  /** Track layout: files whose audio and subtitle tracks match share one. */
  layout: string;
  /** Its track arrangement (set in Tracks, else the source's), in output order. */
  tracks: TrackChoice[];
  info: string;
  /** Width and height in pixels; 0 when the file could not be read. */
  size?: [number, number];
  /** The file's own title tag; "" when it has none. */
  title?: string;
  /** Output file name without extension, when the user set one. */
  outName?: string;
  /** Title for the output, when the user set one; otherwise the source's title is kept. */
  outTitle?: string;
  /** Full path on disk. */
  path?: string;
  /** Length in frames and frame rate (numerator, denominator), for the preview. */
  frames?: number;
  fps?: [number, number];
  chapters?: { frame: number; title: string }[];
  /** First and last frame kept (both kept), set in the preview; absent keeps the whole file. */
  trim?: [number, number];
  /** How far background indexing has got: 0–99 while waiting or indexing, 100 ready, -1 not indexed. */
  index?: number;
}

/** One picture of a preview frame: plain RGB, three bytes a pixel. */
export interface PreviewPicture {
  name: "source" | "result" | "encoded";
  width: number;
  height: number;
  data: Uint8Array;
}

/** A preview frame as the core sends it. */
export interface PreviewFrame {
  frame: number;
  total: number;
  sourceCorrected?: boolean;
  /** Left, top, width and height of the retained area as fractions of the full source. */
  sourceRect?: [number, number, number, number] | null;
  /** Full result dimensions before rounding down to half or quarter resolution. */
  resultSize?: [number, number] | null;
  /** Cut out with FFmpeg because the file is not indexed yet: can be a frame or two off. */
  approx: boolean;
  /** Why the result could not be shown (a layer's problem); the source is shown alone. */
  message: string;
  /** Models shown with a plain enlargement because their engine is not built. */
  standIns: string[];
  index: number;
  /** Pictures are this many times smaller than the real frames (Settings > Preview > Preview resolution). */
  scale: number;
  /** A job is using the GPU, so models are shown as plain enlargements until it ends. */
  gpuBusy?: boolean;
  /** Preview Encode: the encoded stretch's bitrate (kb/s) and a whole file's size at that rate (bytes). */
  encodeStats?: { kbps: number; estimate: number } | null;
  pictures: PreviewPicture[];
}

/** A track as the source file has it (a layout's tracks). How each file arranges them is its ``tracks``. */
export interface Track {
  id: string;
  kind: "Audio" | "Subtitles" | "Fonts" | "Chapters" | "Cover art";
  /** Its number among the source's tracks of its kind (Audio 2); 0 for fonts, chapters and cover art. */
  n: number;
  /** The language's name, and the code the file carries ("jpn"). */
  lang: string;
  code: string;
  /** The usual code for its language ("fra" is "fre"), as preferred languages are compared. */
  usual?: string;
  fmt: string;
  /** The source's own name for it ("" when it has none). */
  name: string;
  default: boolean;
  forced: boolean;
  /** Audio: its channels (2 for stereo, 6 for 5.1), which set a conversion's bitrate. */
  channels?: number;
  /** Audio: its bit depth (16, 24); 0 for lossy formats, which have none. */
  bits?: number;
}

/** An audio track's conversion in Tracks (core/audio.py); none copies the track as it is. */
export interface AudioConvert {
  /** A format from data/audio.toml: "opus", "aac", "flac". */
  format: string;
  /** A bitrate preset: "medium", "high" or "max" (lossless formats have none). */
  quality: string;
  /** Advanced: FFmpeg audio arguments for this track instead of the format and preset. */
  advanced?: boolean;
  args?: string;
}

/** Audio formats a track can be converted to, and the bitrate presets (data/audio.toml). */
export interface AudioFormats {
  presets: { id: string; label: string }[];
  formats: {
    id: string;
    label: string;
    ffmpeg: string;
    lossless: boolean;
    max_per_channel?: number;
    /** kbit/s for each preset, by channel count ("2", "6"). */
    bitrates: Record<string, Record<string, number>>;
  }[];
}

/** One track in a file's arrangement (core/tracks.py), in output order: kept or not, and for audio and
 *  subtitles its name, language code and flags. */
export interface TrackChoice {
  id: string;
  keep: boolean;
  name?: string;
  lang?: string;
  default?: boolean;
  forced?: boolean;
  /** Audio: converted to another format; absent copies it. */
  convert?: AudioConvert;
}

export interface TrackLayout {
  id: string;
  tracks: Track[];
  /** The arrangement a file of this layout starts with (first audio and subtitle default, none forced), and
   *  what Reset goes back to. */
  start: TrackChoice[];
}

export interface QueueItem {
  id: string;
  /** IDs of engine builds this job must follow. */
  depends: string[];
  source: string;
  name: string;
  kind: Kind;
  route: string;
  state: "done" | "running" | "queued" | "failed" | "cancelled";
  progress: number;
  detail: string;
  /** An engine build, queued ahead of the jobs that need it. */
  engine?: boolean;
  /** Converting model weights to ONNX, or downloading a catalog model. */
  convert?: boolean;
  /** Timing a model at a size (Library > Models > Benchmark). */
  benchmark?: boolean;
  /** Timing the encoder at the output size (right-click Encode > Benchmark the encoder). */
  encodeBenchmark?: boolean;
  /** Which encoder settings and size an encoder benchmark is for (EncodeBenchInfo.key). */
  benchKey?: string;
  /** Engine builds: the model id and picture size. */
  model?: string;
  size?: number[];
  /** An engine build asked for as dynamic (any size in a range). */
  dynamic?: boolean;
  /** Unix seconds; 0 until it starts. */
  started?: number;
  finished?: number;
  fps?: number;
  /** Where the finished file was saved. */
  output?: string;
}

/** What starting jobs involves, for the window to confirm (POST /api/queue/check). */
export interface StartCheck {
  jobs: number;
  errors: { file: string; message: string }[];
  warnings: string[];
  timingWarnings: string[];
  existing: string[];
  engines: string[];
  /** Outputs made before whose picture is kept (core/outputs.py): "done" (skipped), "rename", "names"
   *  (edited in place) or "reuse" (a remux taking the video from it). */
  kept?: { file: string; output: string; route: "done" | "rename" | "names" | "reuse"; why: string }[];
  /** Files to be edited in place (Output > Edit the files in place). */
  inPlace?: string[];
}

export interface ExportStats {
  overall: number;
  seconds: number;
  fps: number;
  average: number;
  vsFps?: number;
  wait?: number;
  limit?: "warming" | "processing" | "ffmpeg" | "balanced" | "finishing" | null;
  cpu?: number;
  gpu?: number;
  gpuName?: string;
  /** Memory values in MiB, for the entire device. */
  vram?: number;
  vramTotal?: number;
  history: [number, number][];
  final: boolean;
}

export interface JobDetails {
  performance?: ExportStats | null;
  id: string;
  name: string;
  route: string;
  state: string;
  script: string;
  commands: string;
  output: string;
  log: string[];
}

export interface RuntimeStatus {
  ffmpeg: string;
  vapoursynth: string;
  tensorrt: string;
  gpu: string;
  problems: string[];
}

export interface LogLine {
  time: string;
  level: "info" | "ok" | "warn" | "danger";
  text: string;
}

export interface Project {
  name: string;
  folder: string;
  /** The opened folder on disk; empty for loose files. */
  path?: string;
  groups: Group[];
  sources: Source[];
  recipes: RecipeEntry[];
  /** Filter layers whose saved filter is newer, found when the project was opened. */
  filterUpdates?: FilterUpdate[];
  layouts: TrackLayout[];
  /** Settings > Tracks > Preferred languages, as three-letter codes, for folding other languages away. */
  preferred?: { audio: string[]; subtitles: string[] };
  queue: QueueItem[];
  log: LogLine[];
  preview: {
    source: string;
    /** Width and height in pixels of the first file. */
    source_size: [number, number];
  };
  engine: { state: string; text: string };
}

export interface Bootstrap {
  version: string;
  themes: { themes: Theme[]; problems: string[] };
  schema: Schema;
  settings: { values: Values; problems: string[] };
  project: Project;
  queue: QueueItem[];
  queuePaused: boolean;
  log: LogLine[];
  models: ModelsInfo;
  encoders: Encoder[];
  audio: AudioFormats;
  /** Track languages offered in Tracks (data/languages.toml), Unknown first. */
  languages: { code: string; name: string }[];
  profiles: Profile[];
  filters: { filters: FilterEntry[]; problems: string[] };
  shell: { native: boolean };
  paths: { themes: string; settings: string };
}

/** A saved recipe: built in, or the user's own. */
export interface RecipeEntry {
  id: string;
  name: string;
  description: string;
  builtin: boolean;
  /** Its contents, to tell when the recipe in use has been changed since it was loaded. */
  recipe?: Recipe;
}

/** A saved Encode part. */
export interface Profile {
  id: string;
  name: string;
  description: string;
  builtin: boolean;
  encode: EncodePart;
}

/** The exact script and commands a job would run for one file. */
export interface CommandPreview {
  file: string;
  route: string;
  script: string;
  commands: string;
  output: string;
  problems: { level: "error" | "warn"; message: string }[];
}

/** A show found by title lookup (TVMaze or TMDB). */
export interface TitleShow {
  id: string;
  name: string;
  year: string;
}

/** A TMDB episode group: another numbering of a show's episodes, such as its broadcast seasons. */
export interface TitleGroup {
  id: string;
  name: string;
  /** "TV order", "story arcs"…; "" when TMDB does not say. */
  kind: string;
  seasons: number;
  episodes: number;
}

/** One episode's title from title lookup. */
export interface TitleEpisode {
  season: number;
  episode: number;
  title: string;
}

/** A file Start left out, and why, in words for the window. */
export interface Skipped {
  file: string;
  why: string;
}

/** A model in the catalog (core/catalog.py), with whether it is installed or being downloaded. */
export interface CatalogModel {
  id: string;
  name: string;
  author: string;
  scale: number;
  description: string;
  licence: string;
  licence_url: string;
  page: string;
  url: string;
  kind: "weights" | "onnx";
  size: number;
  sha256: string;
  installed: boolean;
  downloading: boolean;
}

/** A finished encoder benchmark, kept by encoder settings and size (core/encode_bench.py). */
export interface EncodeBenchResult {
  fps: number;
  /** CPU cores the encoder kept busy on average; null where it could not be told. */
  cores: number | null;
  kbps: number;
  frames: number;
  width: number;
  height: number;
  format: string;
  source: string;
  when: string;
}

/** What the encoder benchmark would time for a file and recipe (POST /api/encode/benchmark/info). */
export interface EncodeBenchInfo {
  file: string;
  width: number;
  height: number;
  format: string;
  /** The encoder's FFmpeg arguments, as typed. */
  args: string;
  key: string;
  frames: number;
  result: EncodeBenchResult | null;
  /** Each model in the recipe, at the size it runs at, with its speed from its own benchmark. */
  models: { model: string; name: string; width: number; height: number; fps: number | null; engine: boolean }[];
}
