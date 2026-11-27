import { Info } from "lucide-react";
import type { Project, Recipe, Track } from "../lib/types";
import { Checkbox, Eyebrow, Tag } from "./controls";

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
}: {
  project: Project;
  group: string;
  onToggleKeep: (layout: string, track: string, keep: boolean) => void;
}) {
  const files = project.sources.filter((src) => src.group === group);
  const layouts = project.layouts
    .map((l) => ({ ...l, files: files.filter((f) => f.layout === l.id) }))
    .filter((l) => l.files.length > 0);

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
        </div>
      </div>
      <div className="editor-body">
        <Banner text="Placeholder data. The tracks and names editor arrives in milestone 4. Files whose tracks differ get their own layout below." />
        {layouts.map((layout, i) => (
          <section key={layout.id} className="layout-block">
            <div className="layout-head">
              <Eyebrow>LAYOUT {i + 1}</Eyebrow>
              <span className="muted">
                {layout.files.length} file{layout.files.length === 1 ? "" : "s"} · {describe(layout.tracks)}
              </span>
            </div>
            <div className="editor-grid">
              <section className="surface">
                <div className="surface-head">
                  <Eyebrow small>TRACKS</Eyebrow>
                </div>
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
              </section>
              <section className="surface">
                <div className="surface-head">
                  <Eyebrow small>EPISODES</Eyebrow>
                </div>
                <table className="table">
                  <thead>
                    <tr>
                      <th>File</th>
                      <th>Output name</th>
                      <th>Title</th>
                    </tr>
                  </thead>
                  <tbody>
                    {layout.files.map((src) => {
                      const ep = src.name.match(/E(\d+)/)?.[1];
                      const base = src.name.replace(/\.[^.]+$/, "");
                      return (
                        <tr key={src.id}>
                          <td>{src.name}</td>
                          <td>{ep ? `Example Show S01E${ep}.mkv` : `Example Show ${base}.mkv`}</td>
                          <td className="muted">{ep ? `Episode ${Number(ep)}` : base === "NCOP" ? "Opening (creditless)" : "Ending (creditless)"}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </section>
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}

export function OutputEditor({ recipe }: { recipe: Recipe }) {
  return (
    <div className="editor">
      <div className="bar">
        <div className="bar-title">
          <Eyebrow>OUTPUT</Eyebrow>
          <h2>Where finished files go</h2>
        </div>
      </div>
      <div className="editor-body">
        <Banner text="Output options arrive in milestone 2. Outputs are written as .partial, verified, then renamed into place." />
        <section className="surface narrow">
          <dl className="facts">
            <dt>Container</dt>
            <dd>{recipe.output.container}</dd>
            <dt>Folder</dt>
            <dd>{recipe.output.folder}</dd>
            <dt>Video only</dt>
            <dd>{recipe.output.video_only ? "Yes" : "No"}</dd>
          </dl>
        </section>
      </div>
    </div>
  );
}
