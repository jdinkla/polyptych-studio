"""Discover the option surface the web UI exposes.

Everything here is derived from the repo's own config files
(``image-presets.yaml``, ``pipeline-presets.yaml``, ``prompts/style-transfer/``)
plus a small static table describing per-pipeline capabilities that mirror the
argparse subparsers in ``polyptych.cli``. Keeping this in one place means the SPA selectors stay in sync
with the CLI without hard-coding lists in TypeScript.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

# repo root: .../src/polyptych/server/options.py -> parents[3]
REPO_ROOT = Path(__file__).resolve().parents[3]

STYLE_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")

# Preview thumbnails are stored as ``<name>.thumb.<ext>`` siblings so the chooser
# can show them WITHOUT them being picked up as generation exemplars: the exemplar
# convention (ref_utils.find_style_exemplar) only matches the plain ``<name>.<ext>``
# sibling, never the ``.thumb.`` variant. A real plain-sibling exemplar, if one
# exists, still doubles as a thumbnail (preferred order below).
STYLE_THUMB_SUFFIXES = (
    ".thumb.webp",
    ".thumb.png",
    ".thumb.jpg",
    ".thumb.jpeg",
    *STYLE_IMAGE_SUFFIXES,
)


def _find_thumbnail(md: Path) -> Path | None:
    """Return the preview image for a style preset, if one exists.

    Prefers a dedicated ``<name>.thumb.<ext>`` preview; falls back to a plain
    ``<name>.<ext>`` exemplar sibling.
    """
    for suffix in STYLE_THUMB_SUFFIXES:
        candidate = md.parent / (md.stem + suffix)
        if candidate.exists():
            return candidate
    return None


# Per-pipeline capabilities, mirroring the argparse subparsers in cli.py.
# - subcommand: the CLI verb (slide -> `deck`)
# - default_provider: applied by the pipeline when none is chosen
# - supports_variants: only some subcommands accept --variants
PIPELINES: list[dict[str, Any]] = [
    {
        "name": "slide",
        "subcommand": "deck",
        "label": "Slide deck",
        "default_provider": "gemini",
        "supports_variants": False,
        "description": "Essay → titled slides with one image each.",
    },
    {
        "name": "infographic",
        "subcommand": "infographic",
        "label": "Infographic",
        "default_provider": "gemini",
        "supports_variants": True,
        "description": "Essay → data-dense explanatory infographics.",
    },
    {
        "name": "comic",
        "subcommand": "comic",
        "label": "Comic",
        "default_provider": "gemini",
        "supports_variants": False,
        "description": "Story → finished comic-book pages with panels and lettering.",
    },
]

PROVIDERS = ["gemini", "openai", "xai", "vertex"]
ASPECT_RATIOS = ["16:9", "4:3", "3:4", "9:16", "1:1"]
QUALITIES = ["low", "medium", "high", "xhigh", "max", "auto"]
OUTPUT_FORMATS = ["png", "jpeg", "webp"]
# Recommended sizes (from CLAUDE.md); the field stays free-text in the UI.
SIZES = [
    "1K",
    "2K",
    "1024x1024",
    "1024x1536",
    "1536x1024",
    "1152x2048",
    "2048x1152",
    "2560x1440",
    "3840x2160",
]


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open() as f:
        return yaml.safe_load(f) or {}


def _image_presets() -> list[dict[str, Any]]:
    raw = _load_yaml(REPO_ROOT / "image-presets.yaml")
    return [
        {"name": name, "settings": settings}
        for name, settings in raw.items()
        if isinstance(settings, dict)
    ]


def _pipeline_presets() -> dict[str, list[dict[str, Any]]]:
    raw = _load_yaml(REPO_ROOT / "pipeline-presets.yaml")
    out: dict[str, list[dict[str, Any]]] = {}
    for pipeline, presets in raw.items():
        if not isinstance(presets, dict):
            continue
        out[pipeline] = [
            {"name": name, "settings": settings or {}}
            for name, settings in presets.items()
        ]
    return out


def _styles() -> list[dict[str, Any]]:
    """Scan prompts/style-transfer/<category>/*.md, noting sibling thumbnails."""
    root = REPO_ROOT / "prompts" / "style-transfer"
    styles: list[dict[str, Any]] = []
    if not root.exists():
        return styles
    for md in sorted(root.glob("*/*.md")):
        category = md.parent.name
        thumb = _find_thumbnail(md)
        rel = md.relative_to(REPO_ROOT).as_posix()
        styles.append(
            {
                "name": md.stem,
                "category": category,
                "path": rel,
                "thumbnail": thumb.relative_to(REPO_ROOT).as_posix() if thumb else None,
            }
        )
    return styles


@lru_cache(maxsize=1)
def get_options() -> dict[str, Any]:
    """Assemble the full options payload for ``GET /api/options``."""
    return {
        "pipelines": PIPELINES,
        "imagePresets": _image_presets(),
        "pipelinePresets": _pipeline_presets(),
        "styles": _styles(),
        "providers": PROVIDERS,
        "aspectRatios": ASPECT_RATIOS,
        "qualities": QUALITIES,
        "outputFormats": OUTPUT_FORMATS,
        "sizes": SIZES,
    }


def subcommand_for(pipeline: str) -> str | None:
    for p in PIPELINES:
        if p["name"] == pipeline:
            return p["subcommand"]
    return None


# --------------------------------------------------------------------------- #
# Validation helpers (single source of truth for request-time enum checks).
#
# All of these read from the lru_cached ``get_options()`` so they never re-parse
# YAML and stay in lockstep with what the SPA selectors are populated from.
# --------------------------------------------------------------------------- #

STYLE_TRANSFER_ROOT = (REPO_ROOT / "prompts" / "style-transfer").resolve()


def image_preset_names() -> set[str]:
    return {p["name"] for p in get_options()["imagePresets"]}


def pipeline_preset_names(pipeline: str) -> set[str]:
    return {p["name"] for p in get_options()["pipelinePresets"].get(pipeline, [])}


def validate_style_path(style: str) -> str:
    """Confirm ``style`` resolves to a path inside ``prompts/style-transfer/``.

    The web UI submits the repo-relative posix path that ``_styles()`` produced
    (e.g. ``prompts/style-transfer/anime/anime-dark.md``). We accept anything that,
    once joined to the repo root and fully resolved (following symlinks and
    collapsing ``..``), lands inside the style-transfer tree. Absolute paths,
    ``..`` escapes, and symlink escapes are all rejected because the final
    resolved path won't be under the tree.

    Containment is the security property that matters here (preventing arbitrary
    repo paths from being probed via ``--style``); we deliberately do *not*
    require the file to exist, so this stays a pure path check that doesn't
    couple request validation to filesystem state. The CLI surfaces a missing
    style file on its own.

    Returns the original string on success; raises ``ValueError`` otherwise.
    """
    candidate = Path(style)
    base = REPO_ROOT.resolve()
    # Resolve relative to the repo root; an absolute path stays absolute and will
    # almost certainly fall outside the tree (which is what we want).
    resolved = (base / candidate).resolve()
    try:
        resolved.relative_to(STYLE_TRANSFER_ROOT)
    except ValueError as exc:
        raise ValueError(
            f"style must be a path under prompts/style-transfer/, got: {style!r}"
        ) from exc
    return style
