import { useMemo, useState } from "react";
import type { GeneratedImage, Style } from "../types";
import { Lightbox } from "./Lightbox";

interface Props {
  styles: Style[];
  value: string | null;
  onChange: (path: string | null) => void;
}

export function StylePicker({ styles, value, onChange }: Props) {
  const [query, setQuery] = useState("");
  const [zoom, setZoom] = useState<GeneratedImage | null>(null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return styles;
    return styles.filter(
      (s) => s.name.toLowerCase().includes(q) || s.category.toLowerCase().includes(q),
    );
  }, [styles, query]);

  return (
    <div>
      <input
        type="text"
        className="style-search"
        placeholder={`Search ${styles.length} styles…`}
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      <div className="style-grid">
        <button
          type="button"
          className={`style-chip${value === null ? " active" : ""}`}
          onClick={() => onChange(null)}
        >
          <div className="thumb" />
          <div className="meta">
            <div className="n">No style</div>
            <div className="c">default</div>
          </div>
        </button>
        {filtered.map((s) => (
          <div className="style-chip-wrap" key={s.path}>
            <button
              type="button"
              className={`style-chip${value === s.path ? " active" : ""}`}
              onClick={() => onChange(s.path)}
              title={s.name}
            >
              <div
                className="thumb"
                style={
                  s.thumbnail ? { backgroundImage: `url(/api/assets/${s.thumbnail})` } : undefined
                }
              />
              <div className="meta">
                <div className="n">{s.name.replace(/-/g, " ")}</div>
                <div className="c">{s.category}</div>
              </div>
            </button>
            {s.thumbnail && (
              <button
                type="button"
                className="style-enlarge"
                title="Enlarge preview"
                aria-label={`Enlarge ${s.name} preview`}
                onClick={(e) => {
                  e.stopPropagation();
                  setZoom({
                    name: s.name.replace(/-/g, " "),
                    url: `/api/assets/${s.thumbnail}`,
                    prompt: s.category,
                  });
                }}
              >
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <path d="M8 3H5a2 2 0 0 0-2 2v3M16 3h3a2 2 0 0 1 2 2v3M8 21H5a2 2 0 0 1-2-2v-3M16 21h3a2 2 0 0 0 2-2v-3" />
                </svg>
              </button>
            )}
          </div>
        ))}
      </div>
      <Lightbox image={zoom} onClose={() => setZoom(null)} />
    </div>
  );
}
