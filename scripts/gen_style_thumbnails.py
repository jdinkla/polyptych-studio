#!/usr/bin/env python3
"""Generate style-chooser preview thumbnails for style-transfer presets.

For each ``prompts/style-transfer/<cat>/<name>.md`` this renders the shared
``pixbridge consistency-check`` test scene (a person at a desk — same subject for
every style, so the chooser shows a like-for-like style comparison) in that
style, using OpenAI ``gpt-image-2.5-sunburst`` at ``low`` quality and ``1536x1024``. The
result is downscaled to a small WebP written as ``<name>.thumb.webp`` next to the
preset.

Preview-only by design: the ``.thumb.webp`` name is deliberately distinct from
the plain ``<name>.<ext>`` exemplar sibling, so previews are shown in the web
style chooser (``server/options.py`` -> ``Style.thumbnail``) but are NEVER picked
up as generation reference images (``ref_utils.find_style_exemplar`` only matches
the plain sibling). Regenerating a thumbnail therefore cannot change pipeline
output.

Examples
--------
    # all presets that don't yet have a thumbnail (the cheap default)
    uv run python scripts/gen_style_thumbnails.py

    # just a few, by "<category>/<name>" or bare name
    uv run python scripts/gen_style_thumbnails.py anime/anime-dark noir/pulp-detective-noir

    # rebuild even where a thumbnail exists
    uv run python scripts/gen_style_thumbnails.py anime/anime-dark --force

    # convert already-generated staging PNGs without spending on the API again
    uv run python scripts/gen_style_thumbnails.py --reuse-staging
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
STYLES_ROOT = REPO_ROOT / "prompts" / "style-transfer"
DEFAULT_STAGING = REPO_ROOT / "generated" / "style-thumbs" / "_staging"

# 1024px keeps the lightbox enlarge crisp (the source render is 1536x1024); the
# chooser card downscales it to ~150px. ~60-80KB WebP each.
THUMB_WIDTH = 1024
WEBP_QUALITY = 80
GEN_SIZE = "1536x1024"  # 3:2; the style-chooser card crops to 16:10


def all_presets() -> list[Path]:
    return sorted(STYLES_ROOT.glob("*/*.md"))


def select(presets: list[Path], selectors: list[str]) -> list[Path]:
    """Filter presets by ``<category>/<name>``, bare ``<name>``, or .md path."""
    if not selectors:
        return presets
    chosen: list[Path] = []
    for sel in selectors:
        if sel.endswith(".md"):
            target = Path(sel)
            if not target.is_absolute():
                target = REPO_ROOT / sel
            matches = [m for m in presets if m.resolve() == target.resolve()]
        else:
            matches = [
                m
                for m in presets
                if f"{m.parent.name}/{m.stem}" == sel or m.stem == sel
            ]
        if not matches:
            print(f"  ! no preset matched selector: {sel}", file=sys.stderr)
        chosen.extend(matches)
    # de-dupe, preserve order
    seen: set[Path] = set()
    out: list[Path] = []
    for m in chosen:
        if m not in seen:
            seen.add(m)
            out.append(m)
    return out


def staged_png(staging: Path, md: Path) -> Path:
    """Path consistency-check writes for this style: ``<stem>_openai_01.png``."""
    return staging / f"{md.stem}_openai_01.png"


def generate(md: Path, staging: Path, scene: str | None = None) -> Path | None:
    """Render the test scene in this style into the staging dir. Returns the PNG.

    ``scene`` overrides the default test scene — useful for subject-heavy presets
    (e.g. ones that repeatedly name "the boy") whose text would otherwise hijack
    the default "a person" subject.
    """
    staging.mkdir(parents=True, exist_ok=True)
    cmd = [
        "uv",
        "run",
        "pixbridge",
        "consistency-check",
        str(md),
        "--provider",
        "openai",
        "--quality",
        "low",
        "--count",
        "1",
        "--model",
        "gpt-image-2.5-sunburst",
        "--size",
        GEN_SIZE,
        "--aspect-ratio",
        "16:9",
        "-o",
        str(staging),
    ]
    if scene:
        cmd += ["--scene", scene]
    proc = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True)
    out = staged_png(staging, md)
    if proc.returncode != 0 or not out.exists():
        print(
            f"  ! generation failed for {md.stem}:\n{proc.stderr.strip()}",
            file=sys.stderr,
        )
        return None
    return out


def convert(src: Path, dst: Path, width: int, quality: int) -> int:
    """Downscale ``src`` to ``width`` and save as WebP. Returns bytes written."""
    im = Image.open(src)
    if im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGB")
    w, h = im.size
    if w > width:
        im = im.resize((width, round(h * width / w)), Image.Resampling.LANCZOS)
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst, "WEBP", quality=quality, method=6)
    return dst.stat().st_size


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "selectors",
        nargs="*",
        help="'<category>/<name>', bare '<name>', or .md path; default: all presets",
    )
    ap.add_argument(
        "--force",
        action="store_true",
        help="rebuild even if a thumbnail already exists",
    )
    ap.add_argument(
        "--reuse-staging",
        action="store_true",
        help="use existing staging PNGs instead of calling the API",
    )
    ap.add_argument(
        "--staging",
        type=Path,
        default=DEFAULT_STAGING,
        help=f"staging dir for generated PNGs (default: {DEFAULT_STAGING})",
    )
    ap.add_argument(
        "--width",
        type=int,
        default=THUMB_WIDTH,
        help=f"thumbnail width in px (default: {THUMB_WIDTH})",
    )
    ap.add_argument(
        "--quality",
        type=int,
        default=WEBP_QUALITY,
        help=f"WebP quality 0-100 (default: {WEBP_QUALITY})",
    )
    ap.add_argument(
        "--scene",
        default=None,
        help="override the default test scene (e.g. anchor an adult subject for "
        "character-heavy presets that would otherwise render a child)",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="list what would be done, generate nothing",
    )
    args = ap.parse_args()

    presets = select(all_presets(), args.selectors)
    if not presets:
        print("No presets selected.", file=sys.stderr)
        return 1

    made = skipped = failed = 0
    total_bytes = 0
    for md in presets:
        target = md.parent / f"{md.stem}.thumb.webp"
        if target.exists() and not args.force:
            skipped += 1
            continue
        if args.dry_run:
            print(f"  would build {target.relative_to(REPO_ROOT)}")
            made += 1
            continue

        png = staged_png(args.staging, md)
        if not (args.reuse_staging and png.exists()):
            png = generate(md, args.staging, scene=args.scene)
        if png is None or not png.exists():
            failed += 1
            continue

        size = convert(png, target, args.width, args.quality)
        total_bytes += size
        made += 1
        print(f"  {target.relative_to(REPO_ROOT)}  ({size // 1024}KB)")

    verb = "would build" if args.dry_run else "built"
    print(
        f"\n{verb} {made}, skipped {skipped} (already had thumbnail), failed {failed}"
    )
    if total_bytes:
        print(f"total thumbnail bytes: {total_bytes // 1024}KB")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
