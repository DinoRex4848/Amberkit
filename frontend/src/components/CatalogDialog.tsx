import { useEffect, useState } from "react";
import { CircleAlert, Download, Globe, Scale } from "lucide-react";
import { api, type ApiError } from "../lib/api";
import { nonCommercial } from "../lib/engines";
import type { CatalogModel } from "../lib/types";
import { Eyebrow, Tag } from "./controls";
import { Dialog } from "./Dialog";

const mb = (n: number) => (n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(n / 1e6))} MB`);

/**
 * The model catalog: models that can be downloaded, from Amberkit's catalog and any added in Settings. Each
 * download shows the model's licence first; nothing downloads until it is accepted.
 */
export function CatalogDialog({ onClose, onQueued }: { onClose: () => void; onQueued: (name: string) => void }) {
  const [models, setModels] = useState<CatalogModel[] | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [canConvert, setCanConvert] = useState(true);
  const [error, setError] = useState("");
  const [asking, setAsking] = useState<CatalogModel | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () =>
    api
      .catalog()
      .then((r) => {
        setModels(r.models);
        setProblems(r.problems);
        setCanConvert(r.convert);
      })
      .catch((e: ApiError) => setError(e.message));
  useEffect(() => {
    void load();
  }, []);

  const accept = async () => {
    if (!asking) return;
    setBusy(true);
    try {
      await api.catalogDownload(asking.id, asking.sha256, asking.licence);
      onQueued(asking.name);
      setAsking(null);
      void load();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };

  if (asking)
    return (
      <Dialog
        title={`Download ${asking.name}?`}
        icon={<Scale size={17} className="accent-text" />}
        onClose={() => {
          setAsking(null);
          setError("");
        }}
        actions={
          <>
            <span className="grow" />
            <button
              className="btn"
              onClick={() => {
                setAsking(null);
                setError("");
              }}
            >
              Back
            </button>
            <button className="btn primary" disabled={busy} onClick={() => void accept()}>
              <Download size={13} /> Accept the licence and download
            </button>
          </>
        }
      >
        <div className="dialog-sections">
          {error && (
            <div className="msg msg-warn">
              <CircleAlert size={14} />
              <span>{error}</span>
            </div>
          )}
          <section>
            <Eyebrow small>LICENCE</Eyebrow>
            <p>
              <strong>{asking.licence}</strong>
              {asking.author && <> · by {asking.author}</>}
            </p>
            <p className="muted small">
              The model is its author&apos;s, under this licence: read it before using the model
              {nonCommercial(asking.licence) ? " (NC means non-commercial use only)" : ""}.{" "}
              {asking.licence_url && (
                <a href={asking.licence_url} target="_blank" rel="noreferrer">
                  Read the licence
                </a>
              )}
              {asking.page && (
                <>
                  {" · "}
                  <a href={asking.page} target="_blank" rel="noreferrer">
                    The model&apos;s page
                  </a>
                </>
              )}
            </p>
          </section>
          <section>
            <Eyebrow small>WHAT HAPPENS</Eyebrow>
            <p className="small">
              {mb(asking.size)} download from <span className="mono">{new URL(asking.url).host}</span>, checked against the catalog&apos;s checksum.{" "}
              {asking.kind === "weights"
                ? "It comes as weights, so it is then converted to ONNX (a few seconds) and added to your models."
                : "It is an ONNX model, so it is added to your models as it is."}{" "}
              It shows in the queue while it runs. Its engine is built the first time a job uses it.
            </p>
          </section>
        </div>
      </Dialog>
    );

  return (
    <Dialog
      title="Model catalog"
      icon={<Globe size={17} className="accent-text" />}
      onClose={onClose}
      wide
      actions={
        <>
          <span className="muted small">More catalogs: Settings &gt; Models &amp; engines &gt; Catalog addresses.</span>
          <span className="grow" />
          <button className="btn" onClick={onClose}>
            Close
          </button>
        </>
      }
    >
      <div className="catalog">
        {error && (
          <div className="msg msg-warn">
            <CircleAlert size={14} />
            <span>{error}</span>
          </div>
        )}
        {problems.length > 0 && (
          <div className="msg msg-warn">
            <CircleAlert size={14} />
            <span>{problems.join(" ")}</span>
          </div>
        )}
        {!models && !error && <p className="muted">Reading the catalog…</p>}
        {models?.map((m) => (
          <div key={m.id} className="catalog-row">
            <div className="catalog-main">
              <div className="row catalog-title">
                <strong>{m.name}</strong>
                {m.scale > 0 && <Tag>{m.scale}×</Tag>}
                <Tag kind={nonCommercial(m.licence) ? "warn" : undefined} title="Licence">
                  {m.licence}
                </Tag>
              </div>
              <p className="muted small">
                {m.description} {m.author && <>By {m.author}. </>}
                {mb(m.size)}
                {m.kind === "weights" ? ", converted to ONNX after downloading" : ", ONNX"}.
              </p>
            </div>
            {m.installed ? (
              <span className="muted small">In your models</span>
            ) : m.downloading ? (
              <span className="muted small">In the queue</span>
            ) : (
              <button
                className="btn small"
                disabled={m.kind === "weights" && !canConvert}
                title={m.kind === "weights" && !canConvert ? "Converting weights needs PyTorch: run the setup script again" : `See its licence and download it`}
                onClick={() => {
                  setError("");
                  setAsking(m);
                }}
              >
                <Download size={13} /> Download…
              </button>
            )}
          </div>
        ))}
      </div>
    </Dialog>
  );
}
