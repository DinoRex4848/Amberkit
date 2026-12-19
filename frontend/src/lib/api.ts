import type { GroupChange, LibraryGroup, LibraryTab } from "./libraryGroups";
import type {
  ArgProblem, Bootstrap, ExportStats, EncodePart, EncodeSimple, JobDetails, LogLine, ModelsInfo, Profile, Project, QueueItem, Recipe,
  RecipeEntry, RuntimeStatus, StartCheck, Theme, Values, FilterEntry, FilterTest, Layer, CommandPreview, PreviewFrame, PreviewPicture, TrackChoice, TitleShow, TitleEpisode, TitleGroup, Skipped, CatalogModel, EncodeBenchInfo,
} from "./types";

const TOKEN_KEY = "amberkit-token";

/** One group's part of a Start: its files, its recipe, and what Tracks and Metadata set for each file. */
export interface StartBatch {
  sources: string[];
  recipe: Recipe;
  names: Record<string, { name?: string; title?: string; drop?: string[] }>;
}

/** The session token arrives once in the URL, then lives in sessionStorage. */
function readToken(): string {
  const url = new URL(window.location.href);
  const fromUrl = url.searchParams.get("token");
  if (fromUrl) {
    try {
      sessionStorage.setItem(TOKEN_KEY, fromUrl);
    } catch {
      /* storage unavailable: keep it in memory only */
    }
    url.searchParams.delete("token");
    window.history.replaceState(null, "", url.pathname + url.search + url.hash);
    return fromUrl;
  }
  try {
    return sessionStorage.getItem(TOKEN_KEY) ?? "";
  } catch {
    return "";
  }
}

const token = readToken();

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function call<T>(method: string, path: string, body?: unknown, keepalive = false): Promise<T> {
  const headers: Record<string, string> = { "x-amberkit-token": token };
  if (body !== undefined) headers["content-type"] = "application/json";
  let response: Response;
  try {
    // ``keepalive`` lets a request finish while the window closes.
    response = await fetch(path, { method, headers, keepalive, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiError("Could not reach the Amberkit core.", 0);
  }
  if (!response.ok) {
    let message = response.statusText;
    try {
      message = (await response.json()).detail ?? message;
    } catch {
      /* not JSON */
    }
    throw new ApiError(message, response.status);
  }
  return response.json() as Promise<T>;
}

export const api = {
  bootstrap: () => call<Bootstrap>("GET", "/api/bootstrap"),
  themes: () => call<{ themes: Theme[]; problems: string[] }>("GET", "/api/themes"),
  newTheme: (base: string) =>
    call<{ created: Theme; path: string; themes: Theme[]; problems: string[] }>("POST", "/api/themes/new", { base }),
  encodeSimple: (settings: EncodeSimple) =>
    call<{ ok: boolean; args?: string[]; text?: string; title?: string; summary?: string; problems: ArgProblem[] }>(
      "POST",
      "/api/encode/simple",
      { settings },
    ),
  encodeCheck: (args: string) => call<{ ok: boolean; problems: ArgProblem[] }>("POST", "/api/encode/check", { args }),
  audioCheck: (args: string) => call<{ ok: boolean; problems: ArgProblem[] }>("POST", "/api/audio/check", { args }),
  putSettings: (changes: Values) => call<{ values: Values }>("PUT", "/api/settings", { changes }),
  resetSettings: (category: string) => call<{ values: Values }>("POST", "/api/settings/reset", { category }),
  previewShortcuts: (text: string) => call<{ changes: Record<string, string> }>("POST", "/api/shortcuts/preview", { text }),
  exportShortcuts: () => call<{ text: string } | { path: string | null }>("POST", "/api/shortcuts/export"),
  pickFolder: (title: string, start = "") =>
    call<{ path: string | null }>("POST", "/api/shell/pick-folder", { title, start }),
  reveal: (target: "themes" | "settings" | "models" | "engines" | "recipes" | "profiles" | "filters") =>
    call<{ opened: boolean; path: string }>("POST", "/api/shell/reveal", { target }),
  pickFiles: (title: string, kind: "videos" | "models" | "toml", start = "") =>
    call<{ paths: string[] }>("POST", "/api/shell/pick-files", { title, kind, start }),
  quit: (stopRunning: boolean) => call<{ closing: boolean }>("POST", "/api/shell/quit", { stopRunning }),
  copyImage: async (png: Blob, name: string): Promise<{ copied: boolean; path: string }> => {
    let response: Response;
    try {
      response = await fetch(`/api/shell/copy-image?name=${encodeURIComponent(name)}`, {
        method: "POST",
        headers: { "x-amberkit-token": token, "content-type": "image/png" },
        body: png,
      });
    } catch {
      throw new ApiError("Could not reach the Amberkit core.", 0);
    }
    if (!response.ok) {
      let message = response.statusText;
      try {
        message = (await response.json()).detail ?? message;
      } catch {
        /* not JSON */
      }
      throw new ApiError(message, response.status);
    }
    return response.json() as Promise<{ copied: boolean; path: string }>;
  },
  showFile: (path: string) => call<{ opened: boolean; path: string }>("POST", "/api/shell/show-file", { path }),
  openProject: (folder: string) => call<{ project: Project; log: LogLine[] }>("POST", "/api/project/open", { folder }),
  addFiles: (files: string[]) => call<{ project: Project; log: LogLine[] }>("POST", "/api/project/add", { files }),
  models: () => call<ModelsInfo>("GET", "/api/models"),
  addModel: (path: string) =>
    call<ModelsInfo & { added?: ModelsInfo["models"][number]; converting?: string }>("POST", "/api/models/add", { path }),
  buildEngine: (model: string, width: number, height: number, dynamic = false) =>
    call<{ queued: boolean; message: string }>("POST", "/api/models/engine", { model, width, height, dynamic }),
  runtime: (refresh = false) => call<RuntimeStatus>("GET", `/api/runtime${refresh ? "?refresh=true" : ""}`),
  /** Each batch is one group's files with its recipe, and the names set for them in Metadata. */
  checkStart: (batches: StartBatch[]) => call<StartCheck>("POST", "/api/queue/check", { batches }),
  start: (batches: StartBatch[], existing: string) =>
    call<{ queued: number; skipped: Skipped[]; queue: QueueItem[] }>("POST", "/api/queue/start", { batches, existing }),
  titleSearch: (query: string) => call<{ service: string; shows: TitleShow[] }>("POST", "/api/titles/search", { query }),
  titleEpisodes: (show: string, seasons: number[], group = "") =>
    call<{ episodes: TitleEpisode[] }>("POST", "/api/titles/episodes", { show, seasons, group }),
  titleOrders: (show: string) => call<{ seasons: number[]; groups: TitleGroup[] }>("POST", "/api/titles/orders", { show }),
  titleKey: (key?: string) =>
    key === undefined ? call<{ set: boolean; file: string }>("GET", "/api/titles/key") : call<{ set: boolean; file: string }>("POST", "/api/titles/key", { key }),
  benchmarkModel: (model: string, width: number, height: number) => call<{ queued: boolean }>("POST", "/api/models/benchmark", { model, width, height }),
  encodeBenchmarkInfo: (source: string, recipe: Recipe) => call<EncodeBenchInfo>("POST", "/api/encode/benchmark/info", { source, recipe }),
  benchmarkEncode: (source: string, recipe: Recipe) =>
    call<{ queued: boolean; job: string; key: string }>("POST", "/api/encode/benchmark", { source, recipe }),
  deleteModel: (model: string) => call<ModelsInfo & { deleted: string }>("POST", "/api/models/delete", { model }),
  deleteEngines: (model: string) => call<ModelsInfo & { removed: number }>("POST", "/api/models/delete-engines", { model }),
  engineCache: () => call<{ bytes: number; engines: number; folder: string }>("GET", "/api/engines"),
  clearEngines: () => call<ModelsInfo & { removed: number; bytes: number }>("POST", "/api/engines/clear"),
  catalog: () => call<{ models: CatalogModel[]; problems: string[]; convert: boolean }>("GET", "/api/catalog"),
  /** The checksum and license shown are sent back: the download is refused if the catalog changed since. */
  catalogDownload: (model: string, sha256: string, license: string) =>
    call<{ queued: string }>("POST", "/api/catalog/download", { model, sha256, licence: license }),
  trackStarts: () => call<{ sources: Record<string, TrackChoice[]>; preferred: { audio: string[]; subtitles: string[] } }>("GET", "/api/project/starts"),
  removeSources: (sources: string[]) => call<{ removed: string[] }>("POST", "/api/project/remove", { sources }),
  saveProject: (groups: { id: string; kind: string; recipe: Recipe }[], files: Record<string, unknown>, closing = false) =>
    call<{ saved: string; message: string }>("POST", "/api/project/save", { groups, files }, closing),
  recipes: () => call<{ recipes: RecipeEntry[] }>("GET", "/api/recipes"),
  loadRecipe: (id: string) => call<{ recipe: Recipe }>("POST", "/api/recipes/load", { id }),
  /** ``id``: save over that recipe of the user's (it keeps its file even after a rename). */
  saveRecipe: (recipe: Recipe, name: string, id = "") =>
    call<{ recipe: Recipe; recipes: RecipeEntry[] }>("POST", "/api/recipes/save", { recipe, name, id }),
  deleteRecipe: (id: string) => call<{ recipes: RecipeEntry[] }>("POST", "/api/recipes/delete", { id }),
  importRecipe: (path: string) => call<{ imported: string; recipes: RecipeEntry[] }>("POST", "/api/recipes/import", { path }),
  filters: () => call<{ filters: FilterEntry[]; problems: string[] }>("GET", "/api/filters"),
  saveFilter: (layer: Layer, name: string, category = "", description = "", overwrite = "") =>
    call<{ layer: Layer; waiting: number; filters: FilterEntry[] }>("POST", "/api/filters/save", { layer, name, category, description, overwrite }),
  deleteFilter: (id: string) => call<{ filters: FilterEntry[] }>("POST", "/api/filters/delete", { id }),
  importFilter: (path: string) => call<{ imported: string; filters: FilterEntry[] }>("POST", "/api/filters/import", { path }),
  trustScript: (code: string) => call<{ trusted: boolean }>("POST", "/api/filters/trust", { code }),
  /** One preview frame, or null when a newer request overtook it. */
  previewFrame: async (source: string, frame: number, recipe: Recipe, encode = false): Promise<PreviewFrame | null> => {
    let response: Response;
    try {
      response = await fetch("/api/preview/frame", {
        method: "POST",
        headers: { "x-amberkit-token": token, "content-type": "application/json" },
        body: JSON.stringify({ source, frame, recipe, encode }),
      });
    } catch {
      throw new ApiError("Could not reach the Amberkit core.", 0);
    }
    if (response.status === 204) return null;
    if (!response.ok) {
      let message = response.statusText;
      try {
        message = (await response.json()).detail ?? message;
      } catch {
        /* not JSON */
      }
      throw new ApiError(message, response.status);
    }
    const meta = JSON.parse(response.headers.get("x-amberkit-preview") ?? "{}") as Omit<PreviewFrame, "pictures"> & {
      pictures: { name: PreviewPicture["name"]; width: number; height: number; offset: number; length: number }[];
    };
    const bytes = new Uint8Array(await response.arrayBuffer());
    return { ...meta, pictures: meta.pictures.map((p) => ({ name: p.name, width: p.width, height: p.height, data: bytes.subarray(p.offset, p.offset + p.length) })) };
  },
  testFilter: (source: string, recipe: Recipe, layer: string) => call<FilterTest>("POST", "/api/filters/test", { source, recipe, layer }),
  updateQueuedFilter: (filter: string) => call<{ updated: number }>("POST", "/api/queue/update-filter", { filter }),
  profiles: () => call<{ profiles: Profile[] }>("GET", "/api/profiles"),
  saveProfile: (encode: EncodePart, name: string, description = "", overwrite = false) =>
    call<{ profiles: Profile[] }>("POST", "/api/profiles/save", { encode, name, description, overwrite }),
  deleteProfile: (id: string) => call<{ profiles: Profile[] }>("POST", "/api/profiles/delete", { id }),
  importProfile: (path: string) => call<{ imported: string; profiles: Profile[] }>("POST", "/api/profiles/import", { path }),
  previewCommand: (source: string, recipe: Recipe, names: StartBatch["names"]) =>
    call<CommandPreview>("POST", "/api/queue/preview", { source, recipe, names }),
  libraryGroups: (tab: LibraryTab) => call<LibraryGroup[]>("GET", `/api/library/groups/${tab}`),
  changeLibraryGroups: (tab: LibraryTab, change: GroupChange) => call<LibraryGroup[]>("POST", `/api/library/groups/${tab}`, change),
  rename: (kind: "recipe" | "filter" | "profile" | "model", id: string, name: string, description: string) =>
    call<Record<string, unknown>>("POST", "/api/library/rename", { kind, id, name, description }),
  pauseQueue: (paused: boolean) => call<{ paused: boolean }>("POST", "/api/queue/pause", { paused }),
  cancelWhenDone: () => call<{ action: string; at: number }>("POST", "/api/queue/when-done/cancel"),
  rerunJob: (job: string, acceptTiming = false) =>
    call<{ queued: number; skipped: Skipped[]; timingWarning?: string }>("POST", "/api/queue/rerun", { job, acceptTiming }),
  cancelJob: (job: string) => call<{ queue: QueueItem[] }>("POST", "/api/queue/cancel", { job }),
  moveJob: (job: string, anchor: string, after: boolean) =>
    call<{ queue: QueueItem[] }>("POST", "/api/queue/move", { job, anchor, after }),
  removeJob: (job: string) => call<{ queue: QueueItem[] }>("POST", "/api/queue/remove", { job }),
  clearFinished: () => call<{ queue: QueueItem[] }>("POST", "/api/queue/clear", {}),
  jobDetails: (job: string) => call<JobDetails>("GET", `/api/queue/${encodeURIComponent(job)}`),
};

export type CoreEvent =
  | { type: "hello"; version: string }
  | { type: "progress"; job: string; source: string; progress: number; detail: string; performance?: ExportStats | null }
  | { type: "index"; source: string; percent: number }
  | { type: "queue"; queue: QueueItem[]; paused?: boolean }
  | { type: "log"; line: LogLine }
  /** The countdown to sleep or shut down when the queue finishes: `at` in seconds since 1970, 0 when none. */
  | { type: "when_done"; action: string; at: number };

/** Keeps a WebSocket to the core open, reconnecting with backoff. Returns a closer. */
export function connectEvents(onEvent: (e: CoreEvent) => void, onState: (open: boolean) => void): () => void {
  let ws: WebSocket | null = null;
  let stopped = false;
  let delay = 500;
  let timer: number | undefined;

  const open = () => {
    const scheme = window.location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${scheme}://${window.location.host}/ws?token=${encodeURIComponent(token)}`);
    ws.onopen = () => {
      delay = 500;
      onState(true);
    };
    ws.onmessage = (msg) => {
      try {
        onEvent(JSON.parse(msg.data));
      } catch {
        /* ignore malformed */
      }
    };
    ws.onclose = () => {
      onState(false);
      if (!stopped) {
        timer = window.setTimeout(open, delay);
        delay = Math.min(delay * 2, 8000);
      }
    };
  };
  open();
  return () => {
    stopped = true;
    window.clearTimeout(timer);
    ws?.close();
  };
}
