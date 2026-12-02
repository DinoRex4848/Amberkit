import { useEffect, useMemo, useRef, useState, type ComponentType } from "react";
import { api } from "../lib/api";
import {
  Box,
  Eye,
  FileCog,
  FlaskConical,
  FolderOpen,
  Gauge,
  HardDrive,
  Keyboard,
  Languages,
  Tags,
  MessageCircleQuestion,
  Palette,
  Plus,
  RotateCcw,
  Search,
  SlidersHorizontal,
  Unplug,
  Wrench,
  X,
} from "lucide-react";
import type { Category, PromptDef, Schema, Setting, Shortcut, Theme, Values, RecipeEntry } from "../lib/types";
import { Eyebrow, Kbd, Select, Switch } from "./controls";
import { ThemeCard } from "./ThemeCard";

const ICONS: Record<string, ComponentType<{ size?: number }>> = {
  sliders: SlidersHorizontal,
  palette: Palette,
  keyboard: Keyboard,
  "file-cog": FileCog,
  languages: Languages,
  tags: Tags,
  eye: Eye,
  gauge: Gauge,
  box: Box,
  wrench: Wrench,
  "hard-drive": HardDrive,
  "message-circle-question": MessageCircleQuestion,
  "flask-conical": FlaskConical,
};

interface Props {
  schema: Schema;
  values: Values;
  themes: Theme[];
  native: boolean;
  wiredShortcuts: Set<string>;
  /** For "Recipe for new projects". */
  recipes: RecipeEntry[];
  onChange: (key: string, value: unknown) => void;
  onReset: (category: string) => void;
  onPickFolder: (title: string, start: string) => Promise<string | null>;
  onOpenThemes: () => void;
  onNewTheme: () => void;
  onClose: () => void;
  /** The open category. Kept by the app so it survives closing the panel. */
  category: string;
  onCategory: (id: string) => void;
}

function Unwired() {
  return (
    <span className="unwired" title="Saved, but it does not change anything yet.">
      <Unplug size={10} /> NOT WIRED
    </span>
  );
}

function TextField({ value, onCommit, label, mono }: { value: string; onCommit: (v: string) => void; label: string; mono?: boolean }) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  const commit = () => draft !== value && onCommit(draft);
  return (
    <input
      className={mono ? "input mono" : "input"}
      aria-label={label}
      value={draft}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === "Enter") commit();
        if (e.key === "Escape") {
          setDraft(value);
          e.stopPropagation();
        }
      }}
    />
  );
}

function NumberField({ setting, value, onCommit }: { setting: Setting; value: number; onCommit: (v: number) => void }) {
  const [draft, setDraft] = useState(String(value));
  useEffect(() => setDraft(String(value)), [value]);
  const commit = () => {
    const n = Number(draft);
    if (draft.trim() === "" || Number.isNaN(n)) return setDraft(String(value));
    const clamped = Math.min(setting.max ?? n, Math.max(setting.min ?? n, n));
    setDraft(String(clamped));
    if (clamped !== value) onCommit(clamped);
  };
  return (
    <span className="number-field">
      <input
        className="input num"
        type="number"
        aria-label={setting.label}
        min={setting.min}
        max={setting.max}
        step={setting.step}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => e.key === "Enter" && commit()}
      />
      {setting.unit && <span className="muted">{setting.unit}</span>}
    </span>
  );
}

export function SettingsPanel(props: Props) {
  const { schema, values, onClose, category, onCategory: setCategory } = props;
  const [query, setQuery] = useState("");
  const panel = useRef<HTMLDivElement>(null);
  const search = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    search.current?.focus();
    return () => previous?.focus?.();
  }, []);

  const q = query.trim().toLowerCase();
  const matches = useMemo(() => {
    if (!q) return null;
    const found: { cat: Category; settings: Setting[]; shortcuts: Shortcut[]; prompts: PromptDef[] }[] = [];
    for (const cat of schema.categories) {
      const settings = cat.setting.filter(
        (s) => !["shortcuts", "prompts"].includes(s.kind) && (s.label + " " + s.help + " " + cat.label).toLowerCase().includes(q),
      );
      const shortcuts =
        cat.id === "keyboard" ? schema.shortcuts.filter((s) => (s.label + " " + s.keys).toLowerCase().includes(q)) : [];
      const prompts = cat.id === "prompts" ? schema.prompts.filter((p) => (p.label + " " + p.example).toLowerCase().includes(q)) : [];
      if (settings.length || shortcuts.length || prompts.length) found.push({ cat, settings, shortcuts, prompts });
    }
    return found;
  }, [q, schema]);

  const current = schema.categories.find((c) => c.id === category) ?? schema.categories[0];

  return (
    <div
      className="overlay"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className="dialog settings"
        role="dialog"
        aria-modal="true"
        aria-label="Settings"
        ref={panel}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.stopPropagation();
            if (query) setQuery("");
            else onClose();
          }
        }}
      >
        <div className="settings-top">
          <h1>Settings</h1>
          <label className="search">
            <Search size={14} />
            <input ref={search} placeholder="Find a setting" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Find a setting" />
          </label>
          <span className="grow" />
          <button className="icon-btn" onClick={onClose} aria-label="Close settings" title="Close (Esc)">
            <X size={17} />
          </button>
        </div>
        <div className="settings-main">
          <nav className="settings-nav" aria-label="Settings categories">
            {schema.categories.map((c) => {
              const Icon = ICONS[c.icon] ?? SlidersHorizontal;
              const hit = matches?.some((m) => m.cat.id === c.id);
              return (
                <button
                  key={c.id}
                  className={`nav-item${!matches && c.id === current.id ? " on" : ""}${matches && !hit ? " dimmed" : ""}`}
                  onClick={() => {
                    setQuery("");
                    setCategory(c.id);
                  }}
                >
                  <Icon size={15} />
                  {c.label}
                </button>
              );
            })}
          </nav>
          <div className="settings-body">
            {matches ? (
              matches.length === 0 ? (
                <p className="muted empty">No setting matches “{query}”.</p>
              ) : (
                matches.map((m) => (
                  <section key={m.cat.id} className="settings-section">
                    <Eyebrow>{m.cat.label.toUpperCase()}</Eyebrow>
                    {m.settings.map((s) => (
                      <SettingRow key={s.id} setting={s} {...props} />
                    ))}
                    {m.shortcuts.length > 0 && <ShortcutTable shortcuts={m.shortcuts} wired={props.wiredShortcuts} />}
                    {m.prompts.map((p) => (
                      <PromptRow key={p.id} prompt={p} value={String(values[`prompts.${p.id}`] ?? "ask")} onChange={props.onChange} badge={!p.wired} />
                    ))}
                  </section>
                ))
              )
            ) : (
              <CategoryPage {...props} page={current} />
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function CategoryPage(props: Props & { page: Category }) {
  const { page: category, schema, values } = props;
  const special = category.setting.find((s) => s.kind === "shortcuts" || s.kind === "prompts");
  const wired = category.setting.some((s) => s.wired);
  return (
    <section className="settings-section">
      <div className="settings-head">
        <h2>{category.label}</h2>
        {!wired && category.id !== "keyboard" && <Unwired />}
        <span className="grow" />
        {category.id !== "keyboard" && (
          <button className="btn small" onClick={() => props.onReset(category.id)} title={`Reset every ${category.label} setting to its default`}>
            <RotateCcw size={13} /> Reset {category.label}
          </button>
        )}
      </div>
      {special?.kind === "shortcuts" && (
        <>
          <p className="help">Rebinding, clash warnings, export and import arrive in milestone 2. Shortcuts marked as working already do something.</p>
          <ShortcutTable shortcuts={schema.shortcuts} wired={props.wiredShortcuts} />
        </>
      )}
      {special?.kind === "prompts" && (
        <>
          <p className="help">
            Amberkit asks before deciding something about your work. Each question can keep asking, or always give one answer. Questions arrive with the features they belong to.
          </p>
          {schema.prompts.map((p) => (
            <PromptRow key={p.id} prompt={p} value={String(values[`prompts.${p.id}`] ?? "ask")} onChange={props.onChange} badge={!p.wired} />
          ))}
        </>
      )}
      {!special && category.setting.map((s) => <SettingRow key={s.id} setting={s} {...props} badge={wired} />)}
    </section>
  );
}

/** A service key (TMDB): typed once, kept in a file of its own (keys.toml), never shown again. */
function KeyField({ label }: { label: string }) {
  const [state, setState] = useState<{ set: boolean; file: string } | null>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    api.titleKey().then(setState).catch(() => undefined);
  }, []);
  const save = (key: string) =>
    api
      .titleKey(key)
      .then((r) => {
        setState(r);
        setText("");
        setError("");
      })
      .catch((e: Error) => setError(e.message));
  return (
    <span className="key-field">
      <input
        className="input"
        type="password"
        value={text}
        placeholder={state?.set ? "A key is saved" : "Paste the key"}
        aria-label={label}
        autoComplete="off"
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && text.trim() && save(text)}
      />
      <button className="btn small" disabled={!text.trim()} onClick={() => save(text)}>
        Save
      </button>
      {state?.set && (
        <button className="btn small" onClick={() => save("")}>
          Forget
        </button>
      )}
      {error && <span className="help danger">{error}</span>}
    </span>
  );
}

function SettingRow(props: Props & { setting: Setting; badge?: boolean }) {
  const { setting: s, values, onChange, badge = true } = props;
  const value = values[s.id];

  if (s.kind === "theme") {
    return (
      <div className="setting setting-block">
        <div className="setting-label">
          <span>{s.label}</span>
          {s.help && <span className="help">{s.help}</span>}
        </div>
        <div className="theme-grid">
          {props.themes.map((t) => (
            <ThemeCard key={t.id} theme={t} active={t.id === value} onPick={() => onChange(s.id, t.id)} />
          ))}
        </div>
        <div className="row-gap">
          <button className="btn small" onClick={props.onNewTheme} title="Copy the current theme into your themes folder">
            <Plus size={13} /> New theme
          </button>
          <button className="btn small" onClick={props.onOpenThemes}>
            <FolderOpen size={13} /> Open themes folder
          </button>
        </div>
      </div>
    );
  }

  let control;
  switch (s.kind) {
    case "choice":
      control = <Select label={s.label} value={String(value)} options={s.options ?? []} onChange={(v) => onChange(s.id, v)} />;
      break;
    case "recipe": {
      const options = props.recipes.map((r) => ({ value: r.id, label: r.name }));
      if (!options.some((o) => o.value === value)) options.unshift({ value: String(value), label: `${String(value)} (no longer there)` });
      control = <Select label={s.label} value={String(value)} options={options} onChange={(v) => onChange(s.id, v)} />;
      break;
    }
    case "toggle":
      control = <Switch on={Boolean(value)} onChange={(v) => onChange(s.id, v)} label={s.label} />;
      break;
    case "number":
      control = <NumberField setting={s} value={Number(value)} onCommit={(v) => onChange(s.id, v)} />;
      break;
    case "text":
      control = <TextField label={s.label} value={String(value ?? "")} onCommit={(v) => onChange(s.id, v)} mono={String(s.default).includes("{")} />;
      break;
    case "folder":
      control = (
        <span className="folder-field">
          <TextField label={s.label} value={String(value ?? "")} onCommit={(v) => onChange(s.id, v)} />
          <button
            className="btn small"
            disabled={!props.native}
            title={props.native ? "Choose a folder" : "Folder pickers need the Amberkit window"}
            onClick={async () => {
              const path = await props.onPickFolder(s.label, String(value ?? ""));
              if (path) onChange(s.id, path);
            }}
          >
            Browse
          </button>
        </span>
      );
      break;
    case "secret":
      control = <KeyField label={s.label} />;
      break;
    default:
      control = null;
  }

  return (
    <div className="setting">
      <div className="setting-label">
        <span>
          {s.label}
          {badge && !s.wired && s.kind !== "secret" && <Unwired />}
        </span>
        {s.help && <span className="help">{s.help}</span>}
      </div>
      <div className="setting-control">{control}</div>
    </div>
  );
}

function ShortcutTable({ shortcuts, wired }: { shortcuts: Shortcut[]; wired: Set<string> }) {
  const groups = [...new Set(shortcuts.map((s) => s.group))];
  return (
    <div className="shortcut-table">
      {groups.map((g) => (
        <div key={g}>
          <div className="shortcut-group">
            <Eyebrow small>{g.toUpperCase()}</Eyebrow>
          </div>
          {shortcuts
            .filter((s) => s.group === g)
            .map((s) => (
              <div key={s.id} className="shortcut-row">
                <span>{s.label}</span>
                <span className="grow" />
                {wired.has(s.id) ? <span className="works">WORKS</span> : <Unwired />}
                <Kbd keys={s.keys} />
              </div>
            ))}
        </div>
      ))}
    </div>
  );
}

function PromptRow({
  prompt,
  value,
  onChange,
  badge = true,
}: {
  prompt: PromptDef;
  value: string;
  onChange: (k: string, v: unknown) => void;
  badge?: boolean;
}) {
  return (
    <div className="setting">
      <div className="setting-label">
        <span>
          {prompt.label}
          {badge && <Unwired />}
        </span>
        <span className="help quote">“{prompt.example}”</span>
      </div>
      <div className="setting-control">
        <Select
          label={prompt.label}
          value={value}
          options={[{ value: "ask", label: "Ask me" }, ...prompt.answers]}
          onChange={(v) => onChange(`prompts.${prompt.id}`, v)}
        />
      </div>
    </div>
  );
}
