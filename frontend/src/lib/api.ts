import type { ArgProblem, Bootstrap, EncodeSimple, Theme, Values } from "./types";

const TOKEN_KEY = "amberkit-token";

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

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "x-amberkit-token": token };
  if (body !== undefined) headers["content-type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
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
  putSettings: (changes: Values) => call<{ values: Values }>("PUT", "/api/settings", { changes }),
  resetSettings: (category: string) => call<{ values: Values }>("POST", "/api/settings/reset", { category }),
  pickFolder: (title: string, start = "") =>
    call<{ path: string | null }>("POST", "/api/shell/pick-folder", { title, start }),
  reveal: (target: "themes" | "settings") =>
    call<{ opened: boolean; path: string }>("POST", "/api/shell/reveal", { target }),
};

export type CoreEvent =
  | { type: "hello"; version: string }
  | { type: "progress"; job: string; source: string; progress: number };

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
