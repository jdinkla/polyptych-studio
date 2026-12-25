import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { Lightbox } from "../components/Lightbox";
import type { GeneratedImage, JobDetail, JobStatus } from "../types";

function lineClass(line: string): string {
  if (line.startsWith("$ ")) return "cmd";
  if (line.startsWith("✓")) return "ok";
  if (line.startsWith("✗")) return "err";
  return "";
}

export function Job() {
  const { id } = useParams<{ id: string }>();
  const [detail, setDetail] = useState<JobDetail | null>(null);
  const [log, setLog] = useState<string[]>([]);
  const [status, setStatus] = useState<JobStatus>("queued");
  const [error, setError] = useState<string | null>(null);
  const [zoom, setZoom] = useState<GeneratedImage | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const consoleRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!id) return;
    let active = true;
    setLog([]);
    api
      .getJob(id)
      .then((d) => {
        if (!active) return;
        setDetail(d);
        setStatus(d.status);
      })
      .catch((e) => setError(e.message));

    const close = api.streamEvents(
      id,
      (line) => setLog((l) => [...l, line]),
      (final) => {
        setStatus(final as JobStatus);
        api.getJob(id).then((d) => active && setDetail(d));
      },
    );
    return () => {
      active = false;
      close();
    };
  }, [id]);

  // biome-ignore lint/correctness/useExhaustiveDependencies: scroll on new log
  useEffect(() => {
    const el = consoleRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [log]);

  async function handleCancel() {
    if (!id || cancelling) return;
    setCancelling(true);
    try {
      await api.cancelJob(id);
      setStatus("cancelled");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setCancelling(false);
    }
  }

  if (error) {
    return (
      <main className="container">
        <div className="error-box">{error}</div>
        <Link to="/" className="btn">
          ← Back
        </Link>
      </main>
    );
  }

  const manifest = detail?.manifest ?? null;
  const images = detail?.images ?? [];

  return (
    <main className="container">
      <div style={{ display: "flex", alignItems: "center", gap: 14, marginBottom: 8 }}>
        <h1 className="page-title" style={{ fontSize: 30 }}>
          {detail?.config.pipeline ?? "Run"}
        </h1>
        <span className={`badge ${status}`}>
          <span className="dot" /> {status}
        </span>
      </div>
      <p className="page-sub" style={{ marginBottom: 24 }}>
        {detail?.source_name} · job {id}
      </p>

      <div className="split">
        <div>
          <div className="section-label">Progress</div>
          <div className="console" ref={consoleRef}>
            {log.length === 0 ? (
              <span className="muted">Waiting for output…</span>
            ) : (
              log.map((line, i) => (
                // biome-ignore lint/suspicious/noArrayIndexKey: log is append-only
                <div key={i} className={lineClass(line)}>
                  {line}
                </div>
              ))
            )}
          </div>

          {images.length > 0 && (
            <>
              <div className="section-label" style={{ marginTop: 30 }}>
                Generated images · {images.length}
              </div>
              <div className="gallery">
                {images.map((img) => (
                  <button type="button" key={img.url} className="art" onClick={() => setZoom(img)}>
                    <img src={img.url} alt={img.name} loading="lazy" />
                    <div className="cap">
                      <span>{img.name}</span>
                      {img.prompt && <span>prompt ↗</span>}
                    </div>
                  </button>
                ))}
              </div>
            </>
          )}

          {status === "done" && images.length === 0 && (
            <div className="empty">Finished, but no images were found in the output.</div>
          )}
        </div>

        <aside>
          {manifest && (
            <div className="panel">
              <div className="panel-body">
                <div className="section-label">Manifest</div>
                <dl className="kv">
                  {Object.entries(manifest).map(([k, v]) => (
                    <div key={k} style={{ display: "contents" }}>
                      <dt>{k}</dt>
                      <dd>{Array.isArray(v) ? v.join(", ") : String(v)}</dd>
                    </div>
                  ))}
                </dl>
              </div>
            </div>
          )}
          <div className="btn-row">
            <Link to="/" className="btn">
              New run
            </Link>
            {status === "running" && (
              <button
                type="button"
                className="btn btn-danger"
                onClick={handleCancel}
                disabled={cancelling}
              >
                {cancelling ? "Cancelling…" : "Cancel run"}
              </button>
            )}
          </div>
          {status === "cancelled" && (
            <div className="error-box" style={{ marginTop: 12 }}>
              This run was cancelled.
            </div>
          )}
        </aside>
      </div>

      <Lightbox image={zoom} onClose={() => setZoom(null)} />
    </main>
  );
}
