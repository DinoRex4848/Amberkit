import { useState } from "react";
import { FolderOpen, Info, Link2, PencilLine, Unlink2 } from "lucide-react";
import { BatchNames, cleanName, type NameChange } from "./BatchNames";
import { api } from "../lib/api";
import { useNotify } from "../lib/notify";
import type { Project, Recipe, Source, Track } from "../lib/types";

const stem = (name: string) => name.replace(/\.[^.]+$/, "");

/** Layouts whose names and titles are linked, remembered while Amberkit is open. */
const linkedLayouts = new Set<string>();
import { Checkbox, Eyebrow, Tag, Segmented, Switch } from "./controls";

function Banner({ text }: { text: string }) {
  return (
    <div className="msg msg-info banner">
      <Info size={14} />
      <span>{text}</span>
    </div>
  );
}

/**
 * Centre editor for Tracks & names. Files in the selected group whose tracks
 * match share a layout; each layout gets its own pair of lists, one below the
 * other, and the panel scrolls when there are many. Files in other groups are
 * not shown: they have their own recipe.
 */
export function TracksEditor({
  project,
  group,
  onToggleKeep,
  onNames,
  ext = "mkv",
}: {
  project: Project;
  group: string;
  onToggleKeep: (layout: string, track: string, keep: boolean) => void;
  /** Change output names and titles: a function from each file to its new names. */
  onNames: (ids: string[], fn: (s: Source) => Partial<Source>) => void;
  /** The output's extension, from the recipe's container. */
  ext?: string;
}) {
  const [linked, setLinked] = useState(() => new Set(linkedLayouts));
  const [selected, setSelected] = useState<{ ids: string[]; anchor: string }>({ ids: [], anchor: "" });
  const [batch, setBatch] = useState<{ files: Source[]; linked: boolean } | null>(null);

  const toggleLink = (layoutId: string, files: Source[]) => {
    const next = new Set(linked);
    if (next.has(layoutId)) next.delete(layoutId);
    else {
      next.add(layoutId);
      // From now on a title follows its name: names already typed become titles too.
      onNames(files.filter((f) => f.outName).map((f) => f.id), (f) => ({ outTitle: f.outName }));
    }
    linkedLayouts.clear();
    next.forEach((id) => linkedLayouts.add(id));
    setLinked(next);
  };

  // Click selects one episode, Ctrl+click adds or removes one, Shift+click a run: as in Sources.
  const pick = (files: Source[], id: string, e: React.MouseEvent) => {
    const ids = files.map((f) => f.id);
    if (e.shiftKey && selected.anchor && ids.includes(selected.anchor)) {
      const [a, b] = [ids.indexOf(selected.anchor), ids.indexOf(id)].sort((x, y) => x - y);
      setSelected({ ids: ids.slice(a, b + 1), anchor: selected.anchor });
    } else if (e.ctrlKey || e.metaKey) {
      setSelected({ ids: selected.ids.includes(id) ? selected.ids.filter((x) => x !== id) : [...selected.ids, id], anchor: id });
    } else setSelected({ ids: [id], anchor: id });
  };

  /** Edit names: the selected episodes of this layout, or all of them when none is selected. */
  const openBatch = (layoutId: string, files: Source[]) => {
    const chosen = files.filter((f) => selected.ids.includes(f.id));
    setBatch({ files: chosen.length ? chosen : files, linked: linked.has(layoutId) });
  };

  const applyBatch = (changes: Record<string, NameChange>) => {
    for (const [id, change] of Object.entries(changes)) onNames([id], () => change);
    setBatch(null);
  };
  const files = project.sources.filter((src) => src.group === group);
  const layouts = project.layouts
    .map((l) => ({ ...l, files: files.filter((f) => f.layout === l.id) }))
    .filter((l) => l.files.length > 0)
    // Numbered before hiding, so a layout keeps its number when others are hidden.
    .map((l, i) => ({ ...l, number: i + 1 }));
  // Unticked files are left out of the episode lists, and a layout whose files are all unticked is hidden,
  // until one is ticked again. The name buttons work on the files shown.
  const shown = layouts
    .map((l) => ({ ...l, total: l.files.length, files: l.files.filter((f) => f.ticked) }))
    .filter((l) => l.files.length > 0);
  const hidden = layouts.length - shown.length;

  const describe = (tracks: Track[]) => {
    const audio = tracks.filter((t) => t.kind === "Audio").length;
    const subs = tracks.filter((t) => t.kind === "Subtitles").length;
    return `${audio} audio · ${subs} subtitle${subs === 1 ? "" : "s"}`;
  };

  return (
    <div className="editor">
      <div className="bar">
        <div className="bar-title">
          <Eyebrow>TRACKS & NAMES</Eyebrow>
          <h2>
            {files.length} file{files.length === 1 ? "" : "s"} in {layouts.length} layout{layouts.length === 1 ? "" : "s"}
            {project.groups.length > 1 && ` · group ${group}`}
          </h2>
          {hidden > 0 && (
            <span className="muted">
              {hidden} layout{hidden === 1 ? "" : "s"} hidden: {hidden === 1 ? "its files are" : "their files are"} all unticked
            </span>
          )}
        </div>
      </div>
      <div className="editor-body">
        <Banner text="These are the tracks in your files. Untick a track, the fonts or the chapters to leave them out of the outputs of every file in that layout; reordering and renaming tracks arrive in milestone 4. Output names and titles can be changed in the episode lists; an empty box keeps the source's. Files whose tracks differ get their own layout below." />
        {shown.length === 0 && layouts.length > 0 && (
          <p className="muted">Every file is unticked. Tick a file in Sources to see its tracks and names.</p>
        )}
        {shown.map((layout) => (
          <section key={layout.id} className="layout-block">
            <div className="layout-head">
              <Eyebrow>LAYOUT {layout.number}</Eyebrow>
              <span className="muted">
                {layout.files.length === layout.total
                  ? `${layout.files.length} file${layout.files.length === 1 ? "" : "s"}`
                  : `${layout.files.length} of ${layout.total} files ticked`}{" "}
                · {describe(layout.tracks)}
              </span>
            </div>
            <div className="tracks-grid">
              <section className="surface tracks-box">
                <div className="surface-head">
                  <Eyebrow small>TRACKS</Eyebrow>
                </div>
                <div className="table-scroll">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Keep</th>
                      <th>Track</th>
                      <th>Language</th>
                      <th>Format</th>
                      <th>Name</th>
                      <th>Default</th>
                    </tr>
                  </thead>
                  <tbody>
                    {layout.tracks.map((t) => (
                      <tr key={t.id} className={t.keep ? "" : "off"}>
                        <td>
                          <Checkbox on={t.keep} onChange={(on) => onToggleKeep(layout.id, t.id, on)} label={`Keep ${t.kind} ${t.n || ""}`.trim()} />
                        </td>
                        <td>{t.n ? `${t.kind} ${t.n}` : t.kind}</td>
                        <td>{t.lang}</td>
                        <td>{t.fmt}</td>
                        <td className={t.n ? "" : "muted"}>{t.name}</td>
                        <td>{t.default ? <Tag kind="accent">DEFAULT</Tag> : null}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                </div>
              </section>
              <section
                className="surface episodes-box"
                onKeyDown={(e) => {
                  if (e.key === "F2") {
                    e.preventDefault();
                    openBatch(layout.id, layout.files);
                  } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a" && !(e.target instanceof HTMLInputElement)) {
                    e.preventDefault();
                    setSelected({ ids: layout.files.map((f) => f.id), anchor: layout.files[0]?.id ?? "" });
                  }
                }}
              >
                <div className="surface-head row">
                  <Eyebrow small>EPISODES</Eyebrow>
                  <span className="grow" />
                  <button
                    className={linked.has(layout.id) ? "btn small on" : "btn small"}
                    aria-pressed={linked.has(layout.id)}
                    title={linked.has(layout.id) ? "Names and titles are linked: typing in one fills both. Click to unlink" : "Link names and titles: typing in one fills both"}
                    onClick={() => toggleLink(layout.id, layout.files)}
                  >
                    {linked.has(layout.id) ? <Link2 size={13} /> : <Unlink2 size={13} />} {linked.has(layout.id) ? "Linked" : "Link"}
                  </button>
                  <button
                    className="btn small"
                    title="Edit the selected episodes' names together, one per line (F2). With none selected, all of them"
                    onClick={() => openBatch(layout.id, layout.files)}
                  >
                    <PencilLine size={13} /> Edit names…
                  </button>
                  <button
                    className="btn small"
                    title="Name each output after the file's title"
                    disabled={!layout.files.some((f) => f.title)}
                    onClick={() => onNames(layout.files.map((f) => f.id), (f) => (f.title ? { outName: cleanName(f.outTitle || f.title) } : {}))}
                  >
                    Names from titles
                  </button>
                  <button
                    className="btn small"
                    title="Set each output's title to its file name"
                    onClick={() => onNames(layout.files.map((f) => f.id), (f) => ({ outTitle: f.outName || stem(f.name) }))}
                  >
                    Titles from names
                  </button>
                  <button
                    className="btn small"
                    title="Back to the source's names and titles"
                    onClick={() => onNames(layout.files.map((f) => f.id), () => ({ outName: undefined, outTitle: undefined }))}
                  >
                    Reset
                  </button>
                </div>
                <div className="table-scroll">
                <table className="table episodes-table">
                  <thead>
                    <tr>
                      <th>File</th>
                      <th>Output name</th>
                      <th>Title</th>
                    </tr>
                  </thead>
                  <tbody>
                    {layout.files.map((src) => (
                      <tr key={src.id} className={selected.ids.includes(src.id) ? "sel" : undefined}>
                        <td className="muted file-cell" title="Click to select; Ctrl or Shift to select several, then F2 to edit their names" onClick={(e) => pick(layout.files, src.id, e)}>
                          {src.name}
                        </td>
                        <td>
                          <span className="name-cell">
                            <input
                              className="input cell-input"
                              value={src.outName ?? ""}
                              placeholder={stem(src.name)}
                              aria-label={`Output name for ${src.name}`}
                              onChange={(e) =>
                                onNames([src.id], () =>
                                  linked.has(layout.id) ? { outName: e.target.value, outTitle: e.target.value } : { outName: e.target.value },
                                )
                              }
                            />
                            <span className="muted">.{ext}</span>
                          </span>
                        </td>
                        <td>
                          <input
                            className="input cell-input wide"
                            value={src.outTitle ?? ""}
                            placeholder={src.title || "No title"}
                            aria-label={`Title for ${src.name}`}
                            onChange={(e) =>
                              onNames([src.id], () =>
                                linked.has(layout.id) ? { outTitle: e.target.value, outName: cleanName(e.target.value) } : { outTitle: e.target.value },
                              )
                            }
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                </div>
              </section>
            </div>
          </section>
        ))}
      </div>
      {batch && <BatchNames files={batch.files} linked={batch.linked} ext={ext} onApply={applyBatch} onClose={() => setBatch(null)} />}
    </div>
  );
}

export function OutputEditor({
  recipe,
  onFolder,
  onOutput,
}: {
  recipe: Recipe;
  onFolder: (folder: string) => void;
  onOutput: (patch: Partial<Recipe["output"]>) => void;
}) {
  const { push } = useNotify();
  const choose = async () => {
    try {
      const { path } = await api.pickFolder("Where finished files go", recipe.output.folder);
      if (path) onFolder(path);
    } catch (e) {
      push("warn", "Could not open a folder picker", (e as Error).message);
    }
  };
  return (
    <div className="editor">
      <div className="bar">
        <div className="bar-title">
          <Eyebrow>OUTPUT</Eyebrow>
          <h2>Where finished files go</h2>
        </div>
      </div>
      <div className="editor-body">
        <Banner text="Outputs are written as .partial, checked, then renamed into place. The source is never changed." />
        <section className="surface">
          <div className="form-row padded">
            <label>
              Folder
              <span className="help">
                {recipe.output.folder
                  ? recipe.output.folder
                  : "Not set: Settings > General > Output folder, or else an Amberkit folder beside each source."}
              </span>
            </label>
            <div className="row-actions">
              {recipe.output.folder && (
                <button className="btn small" onClick={() => onFolder("")}>
                  Use the default
                </button>
              )}
              <button className="btn small" onClick={choose}>
                <FolderOpen size={13} /> Choose…
              </button>
            </div>
          </div>
          <div className="form-row padded">
            <label>
              Container
              <span className="help">
                {recipe.output.container === "MP4"
                  ? "MP4 plays on more devices. It cannot hold fonts, picture-based subtitles (PGS, VobSub) or some audio formats (TrueHD, PCM): Amberkit says which before the job starts. ASS subtitles become plain text."
                  : "MKV holds everything: every audio and subtitle format, fonts and chapters."}
              </span>
            </label>
            <Segmented<string>
              value={recipe.output.container}
              onChange={(container) => onOutput({ container })}
              options={[
                { value: "MKV", label: "MKV" },
                { value: "MP4", label: "MP4" },
              ]}
            />
          </div>
          <div className="form-row padded">
            <label>
              Video only
              <span className="help">Leaves out audio, subtitles, fonts and chapters: the output has the picture alone.</span>
            </label>
            <Switch on={recipe.output.video_only} onChange={(video_only) => onOutput({ video_only })} label="Video only" />
          </div>
          <dl className="facts">
            <dt>File name</dt>
            <dd>The source's name, or the one typed in Tracks &amp; names (Settings &gt; Defaults &gt; Output naming pattern)</dd>
          </dl>
        </section>
      </div>
    </div>
  );
}
