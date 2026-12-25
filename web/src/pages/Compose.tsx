import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { Dropzone } from "../components/Dropzone";
import { StylePicker } from "../components/StylePicker";
import type { JobConfig, Options } from "../types";

const blank: JobConfig = { pipeline: "slide" };

export function Compose() {
  const [options, setOptions] = useState<Options | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [cfg, setCfg] = useState<JobConfig>(blank);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const navigate = useNavigate();

  const loadOptions = useCallback(() => {
    setError(null);
    api
      .getOptions()
      .then(setOptions)
      .catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    loadOptions();
  }, [loadOptions]);

  const pipeline = useMemo(
    () => options?.pipelines.find((p) => p.name === cfg.pipeline),
    [options, cfg.pipeline],
  );
  const pipelinePresets = options?.pipelinePresets[cfg.pipeline] ?? [];

  function set<K extends keyof JobConfig>(key: K, value: JobConfig[K]) {
    setCfg((c) => ({ ...c, [key]: value }));
  }

  function pickPipeline(name: string) {
    // Reset pipeline-scoped fields that may not apply to the new pipeline.
    setCfg((c) => ({ ...c, pipeline: name, pipelinePreset: null, variants: null }));
  }

  async function submit() {
    if (!file) {
      setError("Choose a source document first.");
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      const job = await api.createJob(cfg, file);
      navigate(`/jobs/${job.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setSubmitting(false);
    }
  }

  if (!options) {
    return (
      <main className="container">
        {error ? (
          <>
            <div className="error-box">{error}</div>
            <button type="button" className="btn" onClick={loadOptions}>
              Retry
            </button>
          </>
        ) : (
          <p className="muted">Loading…</p>
        )}
      </main>
    );
  }

  const styleLabel = cfg.style
    ? (cfg.style.split("/").pop()?.replace(".md", "").replace(/-/g, " ") ?? null)
    : null;
  const providerLabel =
    cfg.provider ?? (pipeline ? `default · ${pipeline.default_provider}` : null);
  const optionsSet = Boolean(
    cfg.imagePreset ||
      cfg.provider ||
      cfg.quality ||
      cfg.size ||
      cfg.aspectRatio ||
      cfg.pipelinePreset ||
      cfg.variants,
  );

  return (
    <main className="container">
      <h1 className="page-title">Compose a polyptych</h1>
      <p className="page-sub">
        Upload a source document, choose a pipeline and a visual style, then generate. Text is
        produced by the multi-provider engine; images by your chosen provider.
      </p>

      {error && <div className="error-box">{error}</div>}

      <div className="composer">
        <div className="composer-main">
          <section className={`panel step${file ? " done" : ""}`}>
            <div className="step-head">
              <span className="step-num">{file ? "✓" : 1}</span>
              <div className="step-headings">
                <div className="step-title">Source</div>
                <div className="step-hint">The document to transform</div>
              </div>
            </div>
            <div className="panel-body">
              <Dropzone file={file} onFile={setFile} />
            </div>
          </section>

          <section className="panel step done">
            <div className="step-head">
              <span className="step-num">✓</span>
              <div className="step-headings">
                <div className="step-title">Pipeline</div>
                <div className="step-hint">How the source becomes a polyptych</div>
              </div>
            </div>
            <div className="panel-body">
              <div className="pipeline-grid">
                {options.pipelines.map((p) => (
                  <button
                    type="button"
                    key={p.name}
                    className={`pipeline-card${cfg.pipeline === p.name ? " active" : ""}`}
                    onClick={() => pickPipeline(p.name)}
                  >
                    <div className="name">{p.label}</div>
                    <div className="desc">{p.description}</div>
                  </button>
                ))}
              </div>
            </div>
          </section>

          <section className={`panel step${cfg.style ? " done" : ""}`}>
            <div className="step-head">
              <span className="step-num">{cfg.style ? "✓" : 3}</span>
              <div className="step-headings">
                <div className="step-title">Style transfer</div>
                <div className="step-hint">Optional — the visual look of the images</div>
              </div>
            </div>
            <div className="panel-body">
              <StylePicker
                styles={options.styles}
                value={cfg.style ?? null}
                onChange={(v) => set("style", v)}
              />
            </div>
          </section>

          <section className={`panel step${optionsSet ? " done" : ""}`}>
            <div className="step-head">
              <span className="step-num">{optionsSet ? "✓" : 4}</span>
              <div className="step-headings">
                <div className="step-title">Image options</div>
                <div className="step-hint">Optional — sensible defaults apply</div>
              </div>
            </div>
            <div className="panel-body">
              <div className="grid-3">
                <label className="field">
                  <span className="lbl">Image preset</span>
                  <select
                    value={cfg.imagePreset ?? ""}
                    onChange={(e) => set("imagePreset", e.target.value || null)}
                  >
                    <option value="">— none —</option>
                    {options.imagePresets.map((p) => (
                      <option key={p.name} value={p.name}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="field">
                  <span className="lbl">
                    Provider{" "}
                    {pipeline && (
                      <span className="muted">(default: {pipeline.default_provider})</span>
                    )}
                  </span>
                  <select
                    value={cfg.provider ?? ""}
                    onChange={(e) => set("provider", e.target.value || null)}
                  >
                    <option value="">— default —</option>
                    {options.providers.map((p) => (
                      <option key={p} value={p}>
                        {p}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="field">
                  <span className="lbl">Quality</span>
                  <select
                    value={cfg.quality ?? ""}
                    onChange={(e) => set("quality", e.target.value || null)}
                  >
                    <option value="">— default —</option>
                    {options.qualities.map((q) => (
                      <option key={q} value={q}>
                        {q}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="field">
                  <span className="lbl">Size</span>
                  <select
                    value={cfg.size ?? ""}
                    onChange={(e) => set("size", e.target.value || null)}
                  >
                    <option value="">— default —</option>
                    {options.sizes.map((s) => (
                      <option key={s} value={s}>
                        {s}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="field">
                  <span className="lbl">Aspect ratio</span>
                  <select
                    value={cfg.aspectRatio ?? ""}
                    onChange={(e) => set("aspectRatio", e.target.value || null)}
                  >
                    <option value="">— default —</option>
                    {options.aspectRatios.map((a) => (
                      <option key={a} value={a}>
                        {a}
                      </option>
                    ))}
                  </select>
                </label>

                {pipelinePresets.length > 0 && (
                  <label className="field">
                    <span className="lbl">Pipeline preset</span>
                    <select
                      value={cfg.pipelinePreset ?? ""}
                      onChange={(e) => set("pipelinePreset", e.target.value || null)}
                    >
                      <option value="">— none —</option>
                      {pipelinePresets.map((p) => (
                        <option key={p.name} value={p.name}>
                          {p.name}
                        </option>
                      ))}
                    </select>
                  </label>
                )}

                {pipeline?.supports_variants && (
                  <label className="field">
                    <span className="lbl">Variants</span>
                    <input
                      type="number"
                      min={1}
                      max={5}
                      value={cfg.variants ?? ""}
                      placeholder="default"
                      onChange={(e) =>
                        set("variants", e.target.value ? Number(e.target.value) : null)
                      }
                    />
                  </label>
                )}
              </div>
            </div>
          </section>
        </div>

        <aside className="composer-rail">
          <div className="rail-card">
            <div className="rail-title">Your composition</div>
            <dl className="recipe">
              <div className="recipe-row">
                <dt>Source</dt>
                <dd className={file ? "" : "unset"}>{file?.name ?? "Not chosen"}</dd>
              </div>
              <div className="recipe-row">
                <dt>Pipeline</dt>
                <dd>{pipeline?.label ?? cfg.pipeline}</dd>
              </div>
              <div className="recipe-row">
                <dt>Style</dt>
                <dd className={styleLabel ? "" : "unset"}>{styleLabel ?? "No style"}</dd>
              </div>
              <div className="recipe-row">
                <dt>Provider</dt>
                <dd>{providerLabel}</dd>
              </div>
              <div className="recipe-row">
                <dt>Quality</dt>
                <dd className={cfg.quality ? "" : "unset"}>{cfg.quality ?? "default"}</dd>
              </div>
              {cfg.imagePreset && (
                <div className="recipe-row">
                  <dt>Preset</dt>
                  <dd>{cfg.imagePreset}</dd>
                </div>
              )}
            </dl>
            <button
              type="button"
              className="btn btn-primary btn-block"
              onClick={submit}
              disabled={submitting || !file}
            >
              {submitting ? "Starting…" : "Generate"}
            </button>
            <p className="rail-note">
              {file
                ? "Text runs on the multi-provider engine; images on your chosen provider."
                : "Choose a source document to begin."}
            </p>
          </div>
        </aside>
      </div>
    </main>
  );
}
