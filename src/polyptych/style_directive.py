"""The STYLE block for image prompts that carry a style preset's own text.

The comic pages and the reference sheets are assembled in code, so the preset
text goes into the image prompt directly. Both build that section through
:func:`build_style_block`, which does two things a plain ``STYLE: {text}`` dump
does not:

- It frames the preset as a *drawing* directive. Several presets describe their
  look in photographic language ("film grain", "this was photographed"), and
  without the framing whole pages come out as photo-comics.
- It drops the parts of a preset file that are written for people: the design
  rationale ahead of the canonical "Style Transfer Prompt" block, and the
  trailing list of technique flags.
"""

from __future__ import annotations

import re
from typing import Literal

StyleKind = Literal["character_sheet", "location_sheet", "item_sheet", "comic_page"]

DEFAULT_COMIC_STYLE = "Classic comic-book art with bold inking and flat color."

_TECHNIQUE_MARKER = "\n**Allowed Rendering Techniques**"

# Tolerant match for the canonical-block heading: "# Style Prompt", "##
# Style Transfer Prompt", optionally followed by a title
# (e.g. "## Style Transfer Prompt: Vintage Editorial Noir"). Case-insensitive
# and anchored to the start of a line so it only matches real headings.
_CANONICAL_HEADING_RE = re.compile(
    r"^#{1,6}\s+Style(?:\s+Transfer)?\s+Prompt\b", re.IGNORECASE | re.MULTILINE
)

# Shared clauses. Every kind gets the full anti-photoreal core; only the
# scope wording, the medium sentence, and the anti-default list vary.
_PHOTO_LANGUAGE_CLAUSE = (
    "If the style below describes a photographic look (film grain, exposure, "
    '"this was photographed"), treat that as a mood to EVOKE in drawn line '
    "and color — never as an instruction to produce an actual photograph."
)


def extract_canonical_block(style_prompt: str) -> str:
    """Return only the canonical "Style Transfer Prompt" block, if present.

    Some presets carry the heading more than once; the last one wins, so any
    framing text between the headings is dropped with the commentary. Presets
    without the heading are returned unchanged.
    """
    matches = list(_CANONICAL_HEADING_RE.finditer(style_prompt))
    if not matches:
        return style_prompt
    return style_prompt[matches[-1].start() :]


def strip_technique_block(style_prompt: str) -> str:
    """Strip machine-facing tail sections from a style markdown before inlining.

    Style presets end with an ``**Allowed Rendering Techniques**`` block listing
    internal technique flags (e.g. ``emotional_weather``) that the shot planner
    consumes but that mean nothing to an image model — left in, they leak a bare
    snake_case token into the generation prompt. This drops that block. It assumes
    the block is the file's trailing section (true for every current preset); if
    the marker is absent the style is returned unchanged.
    """
    head, _, _ = style_prompt.partition(_TECHNIQUE_MARKER)
    return head.rstrip()


def _header(scope: str, medium: str, defaults: str) -> str:
    return (
        "STYLE: (PRIMARY DIRECTIVE — this governs the line, color, shading "
        f"and finish of the ENTIRE {scope}. {medium}. Do NOT render it "
        "photorealistically, as a 3D/CGI render, a matte painting, or "
        f"airbrushed digital art, and do NOT default to {defaults}, unless "
        f"the style itself calls for it. {_PHOTO_LANGUAGE_CLAUSE})"
    )


_HEADERS: dict[str, str] = {
    "character_sheet": _header(
        scope="sheet; render every view hand-made in this style",
        medium=(
            "This is a hand-DRAWN illustration of a fictional character — "
            "NOT a photograph of a real person"
        ),
        defaults=(
            "painterly digital concept-art, a 3D/game character turnaround, "
            "or anime line art"
        ),
    ),
    "location_sheet": _header(
        scope="image",
        medium=(
            "This is a hand-DRAWN illustration in the style below — a "
            "comic-album establishing panel, NOT a photograph"
        ),
        defaults="painterly concept-art or anime",
    ),
    "item_sheet": _header(
        scope="image; render both views hand-made in this style",
        medium="This is a hand-DRAWN illustration — NOT a photograph",
        defaults="painterly digital concept-art or anime",
    ),
    "comic_page": _header(
        scope="page: every panel, every figure, every background, and the lettering",
        medium=(
            "This is a hand-DRAWN comic-book page — drawn panels, NOT a "
            "photograph, NOT a photo-comic of real people"
        ),
        defaults="painterly concept-art or anime",
    ),
}


# Most presets describe an era, places and stock characters of their own, which
# would otherwise compete with the story's.
_STYLE_SCOPE = (
    "(End of the STYLE. It decides HOW things are drawn. WHAT is drawn comes from "
    "the sections below: where the STYLE names its own era, places, objects or "
    "characters, the ones below replace them.)"
)


def build_style_block(style_prompt: str, kind: StyleKind) -> list[str]:
    """Lines for the leading STYLE block: framed header + sanitized style text.

    The header carries the anti-photoreal guard for the given subject kind.
    The style text is sanitized in two passes: first
    :func:`extract_canonical_block` narrows it to the canonical "Style
    Transfer Prompt" block when the preset has one (dropping human-facing
    commentary that precedes it), then :func:`strip_technique_block` drops
    the trailing machine-facing technique block. Order matters here only in
    that the technique block always sits at the end of whichever text
    survives extraction, so stripping it after is always correct. Callers
    append their own separators/scaffolding after these lines. The block ends
    with a note that limits the preset to the look, not the content.
    """
    canonical = extract_canonical_block(style_prompt)
    return [_HEADERS[kind], strip_technique_block(canonical), "", _STYLE_SCOPE]
