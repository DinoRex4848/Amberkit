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
  | "choice" | "theme" | "toggle" | "number" | "text" | "folder" | "secret" | "shortcuts" | "prompts";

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
  min: number;
  max: number;
  step: number;
  value: number;
}

export interface Layer {
  id: string;
  type: string;
  title: string;
  summary: string;
  enabled: boolean;
  settings: LayerSetting[];
  help: string;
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
  video: { enabled: boolean; layers: Layer[] };
  encode: EncodePart;
  tracks: { enabled: boolean; items: { id: string; title: string; summary: string; enabled: boolean }[] };
  output: { container: string; folder: string; video_only: boolean };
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
  info: string;
}

export interface Track {
  id: string;
  kind: "Audio" | "Subtitles" | "Fonts" | "Chapters";
  n: number;
  lang: string;
  fmt: string;
  name: string;
  keep: boolean;
  default: boolean;
}

export interface TrackLayout {
  id: string;
  tracks: Track[];
}

export interface QueueItem {
  id: string;
  source: string;
  name: string;
  kind: Kind;
  route: string;
  state: "done" | "running" | "queued" | "failed";
  progress: number;
  detail: string;
}

export interface LogLine {
  time: string;
  level: "info" | "ok" | "warn" | "danger";
  text: string;
}

export interface Project {
  name: string;
  folder: string;
  groups: Group[];
  sources: Source[];
  recipes: string[];
  layouts: TrackLayout[];
  queue: QueueItem[];
  log: LogLine[];
  preview: {
    source: string;
    frame: number;
    position: string;
    duration: string;
    /** Width and height in pixels. */
    source_size: [number, number];
    result_size: [number, number];
    trim: [number, number];
    playhead: number;
  };
  engine: { state: string; text: string };
}

export interface Bootstrap {
  version: string;
  themes: { themes: Theme[]; problems: string[] };
  schema: Schema;
  settings: { values: Values; problems: string[] };
  project: Project;
  encoders: Encoder[];
  shell: { native: boolean };
  paths: { themes: string; settings: string };
}
