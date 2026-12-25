import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { Lightbox } from "../components/Lightbox";
import type { GeneratedImage, Style } from "../types";

export function Styles() {
  const [styles, setStyles] = useState<Style[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [zoom, setZoom] = useState<GeneratedImage | null>(null);

  useEffect(() => {
    api
      .getOptions()
      .then((o) => setStyles(o.styles))
      .catch((e) => setError(e.message));
  }, []);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return styles;
    return styles.filter(
      (s) => s.name.toLowerCase().includes(q) || s.category.toLowerCase().includes(q),
    );
  }, [styles, query]);

  const byCategory = useMemo(() => {
    const groups = new Map<string, Style[]>();
    for (const s of filtered) {
      const list = groups.get(s.category) ?? [];
      list.push(s);
      groups.set(s.category, list);
    }
    return [...groups.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [filtered]);

  return (
    <main className="container">
      <h1 className="page-title">Styles</h1>
      <p className="page-sub">
        {styles.length} visual style-transfer presets across {byCategory.length} categories.
      </p>
      {error && <div className="error-box">{error}</div>}
      <input
        type="text"
        className="style-search"
        placeholder={`Search ${styles.length} styles…`}
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      {byCategory.map(([category, items]) => (
        <section key={category} className="style-category">
          <h2 className="style-category-title">
            {category} <span className="muted">· {items.length}</span>
          </h2>
          <div className="style-grid style-grid-overview">
            {items.map((s) => {
              const label = s.name.replace(/-/g, " ");
              return (
                <div className="style-chip-wrap" key={s.path}>
                  <button
                    type="button"
                    className="style-chip"
                    title={s.thumbnail ? "Enlarge preview" : s.name}
                    disabled={!s.thumbnail}
                    onClick={() =>
                      s.thumbnail &&
                      setZoom({
                        name: label,
                        url: `/api/assets/${s.thumbnail}`,
                        prompt: s.category,
                      })
                    }
                  >
                    <div
                      className="thumb"
                      style={
                        s.thumbnail
                          ? { backgroundImage: `url(/api/assets/${s.thumbnail})` }
                          : undefined
                      }
                    />
                    <div className="meta">
                      <div className="n">{label}</div>
                      <div className="c">{s.category}</div>
                    </div>
                  </button>
                </div>
              );
            })}
          </div>
        </section>
      ))}
      <Lightbox image={zoom} onClose={() => setZoom(null)} />
    </main>
  );
}
