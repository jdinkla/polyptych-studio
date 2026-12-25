"""Tests for the shared STYLE directive block (style_directive module).

Every reference-sheet and comic-page prompt that takes a style preset frames it
with one shared anti-photoreal directive. Of a preset with a canonical "Style
Transfer Prompt" heading only that block is inlined (from the last such heading
on); a preset without one is inlined whole.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from polyptych.style_directive import (
    _CANONICAL_HEADING_RE,
    _HEADERS,
    build_style_block,
    extract_canonical_block,
    strip_technique_block,
)

ALL_KINDS = ("character_sheet", "location_sheet", "item_sheet", "comic_page")

REPO_ROOT = Path(__file__).resolve().parents[2]
VINTAGE_EDITORIAL_NOIR = (
    REPO_ROOT / "prompts" / "style-transfer" / "noir" / "vintage-editorial-noir.md"
)

# A style markdown ending in the machine-facing technique block that the shot
# planner reads but the image model cannot.
STYLE_WITH_INTERNAL_BLOCK = (
    "# Some Style\n\n"
    "A clean confident line.\n\n"
    "**Allowed Rendering Techniques**\n"
    "- `emotional_weather`\n"
)


class TestAntiPhotorealGuard:
    """The core invariant, per kind."""

    @pytest.mark.parametrize("kind", ALL_KINDS)
    def test_every_kind_forbids_photographs(self, kind):
        header = _HEADERS[kind]
        assert "PRIMARY DIRECTIVE" in header
        assert "hand-DRAWN" in header
        assert "NOT a photograph" in header
        assert "photorealistically" in header
        assert "3D/CGI render" in header

    @pytest.mark.parametrize("kind", ALL_KINDS)
    def test_every_kind_reinterprets_photographic_language(self, kind):
        # The trigger for presets whose own text says "this was
        # photographed" (most of the noir/period-art families). The guard must
        # tell the model to treat that as a look to evoke in drawn form.
        header = _HEADERS[kind]
        assert "photographic look" in header
        assert "EVOKE" in header
        assert "never as an instruction to produce an actual photograph" in header

    def test_character_sheet_names_the_real_person_failure(self):
        # The observed failure was a literal studio photograph of a real woman.
        assert "NOT a photograph of a real person" in _HEADERS["character_sheet"]

    def test_comic_page_forbids_photo_comic(self):
        # Whole rendered pages drifted to fumetti (photo-comic) under
        # photo-styled presets.
        assert "NOT a photo-comic" in _HEADERS["comic_page"]
        assert "the lettering" in _HEADERS["comic_page"]


class TestBuildStyleBlock:
    @pytest.mark.parametrize("kind", ALL_KINDS)
    def test_returns_header_then_sanitized_style(self, kind):
        lines = build_style_block(STYLE_WITH_INTERNAL_BLOCK, kind)
        assert lines[0] == _HEADERS[kind]
        assert "A clean confident line." in lines[1]
        # The preset governs the look; the story keeps its own era and places.
        assert "HOW things are drawn" in lines[-1]

    @pytest.mark.parametrize("kind", ALL_KINDS)
    def test_strips_technique_block_for_every_kind(self, kind):
        joined = "\n".join(build_style_block(STYLE_WITH_INTERNAL_BLOCK, kind))
        assert "emotional_weather" not in joined
        assert "Allowed Rendering Techniques" not in joined


class TestStripTechniqueBlock:
    def test_strips_trailing_block(self):
        assert strip_technique_block(STYLE_WITH_INTERNAL_BLOCK) == (
            "# Some Style\n\nA clean confident line."
        )

    def test_no_marker_returns_text_unchanged_but_rstripped(self):
        assert strip_technique_block("plain style\n") == "plain style"


class TestExtractCanonicalBlock:
    """narrow a preset to its canonical machine-facing block."""

    def test_single_heading_keeps_only_heading_onward(self):
        style = (
            "# Some Style\n\n"
            "This is human-facing commentary about references and mood.\n\n"
            "## Style Transfer Prompt\n\n"
            "**Core Aesthetic**\nA clean confident line.\n"
        )
        extracted = extract_canonical_block(style)
        assert extracted.startswith("## Style Transfer Prompt")
        assert "human-facing commentary" not in extracted
        assert "A clean confident line." in extracted

    def test_title_in_heading_at_top_of_file_is_kept_whole(self):
        # Shape seen across the anime presets: the heading IS line 1, so
        # there is no preamble to drop and extraction is a no-op.
        style = "# Style Prompt: **1930s Gothic Noir Anime**\n\nBody text.\n"
        assert extract_canonical_block(style) == style

    def test_bare_heading_variant_matches_without_transfer(self):
        # Some presets use "# Style Prompt:" (no "Transfer") — the tolerant
        # regex must still match.
        style = "Preamble.\n\n# Style Prompt: Something\n\nBody.\n"
        extracted = extract_canonical_block(style)
        assert extracted.startswith("# Style Prompt: Something")

    def test_two_headings_selects_the_last_match(self):
        # vintage-editorial-noir's actual shape: a titled heading mid-file
        # followed by a bare repeat. The LAST one wins, dropping the framing
        # text in between.
        style = (
            "## The Style: Something\n\n"
            "Long human-facing essay about typography and absence.\n\n"
            "## Style Transfer Prompt: **Titled Variant**\n\n"
            "You can use this as a canonical block.\n\n"
            "### Style Transfer Prompt\n\n"
            "**Core Aesthetic**\nThe real generation-ready prompt.\n"
        )
        extracted = extract_canonical_block(style)
        assert extracted.startswith("### Style Transfer Prompt")
        assert "You can use this as a canonical block." not in extracted
        assert "Long human-facing essay" not in extracted
        assert "The real generation-ready prompt." in extracted

    def test_no_heading_falls_back_to_whole_file_unchanged(self):
        style = (
            "# Some Field-Based Style\n\n"
            "## Visual Identity\nA conceptual anchor.\n\n"
            "## Core Aesthetic\n- bullet one\n- bullet two\n"
        )
        assert extract_canonical_block(style) == style

    def test_heading_match_is_case_insensitive(self):
        style = "Preamble.\n\n## style transfer prompt\n\nBody.\n"
        extracted = extract_canonical_block(style)
        assert extracted.startswith("## style transfer prompt")

    def test_heading_requires_start_of_line(self):
        # A heading-shaped phrase that isn't actually a heading (no leading
        # '#') must not be mistaken for the marker.
        style = "This essay discusses the Style Transfer Prompt concept.\n\nBody.\n"
        assert extract_canonical_block(style) == style


class TestExtractionInteractsWithTechniqueStrip:
    """The Allowed-Rendering-Techniques strip still applies after
    extraction — via build_style_block, which chains both passes."""

    @pytest.mark.parametrize("kind", ALL_KINDS)
    def test_technique_block_inside_canonical_block_is_stripped(self, kind):
        style = (
            "# Some Style\n\n"
            "Human-facing preamble that should be dropped.\n\n"
            "## Style Transfer Prompt\n\n"
            "**Core Aesthetic**\nA clean confident line.\n\n"
            "**Allowed Rendering Techniques**\n"
            "- `emotional_weather`\n"
        )
        joined = "\n".join(build_style_block(style, kind))
        assert "Human-facing preamble" not in joined
        assert "emotional_weather" not in joined
        assert "Allowed Rendering Techniques" not in joined
        assert "A clean confident line." in joined

    @pytest.mark.parametrize("kind", ALL_KINDS)
    def test_fallback_preset_still_gets_technique_block_stripped(self, kind):
        # No canonical heading: extraction is a no-op, but the technique
        # strip must still run on the whole file.
        joined = "\n".join(build_style_block(STYLE_WITH_INTERNAL_BLOCK, kind))
        assert "emotional_weather" not in joined
        assert "A clean confident line." in joined


class TestVintageEditorialNoirRealFile:
    """vintage-editorial-noir's pre-block commentary (typography,
    people-absent directives) must not reach comic page prompts. Exercised
    against the real preset file, not a fixture, so it fails the moment the
    file's shape drifts from the two-heading case this was written for."""

    @pytest.fixture(autouse=True)
    def _require_file(self):
        if not VINTAGE_EDITORIAL_NOIR.exists():
            pytest.skip("vintage-editorial-noir.md not found in this checkout")

    def _load(self) -> str:
        return VINTAGE_EDITORIAL_NOIR.read_text()

    def test_file_has_two_canonical_headings(self):
        # Pin the shape the extraction logic was built for; if this preset
        # is edited down to one heading, this test documents the change.
        matches = list(_CANONICAL_HEADING_RE.finditer(self._load()))
        assert len(matches) == 2

    def test_comic_page_prompt_drops_pre_block_commentary(self):
        joined = "\n".join(build_style_block(self._load(), "comic_page"))
        # The harmful pre-block commentary named in the task description —
        # all of it lives BEFORE the last "Style Transfer Prompt" heading
        # (lines 1-78 of the real file), distinct from the canonical block's
        # own "**Subjects**" sentence about absent people, which legitimately
        # survives (see test_comic_page_prompt_keeps_the_canonical_prompt_body).
        assert "Typography as authority" not in joined
        assert "Serif headlines" not in joined
        assert "People often seen" not in joined
        assert "This was photographed, not designed" not in joined
        assert "You can use this as a canonical block." not in joined

    def test_comic_page_prompt_keeps_the_canonical_prompt_body(self):
        joined = "\n".join(build_style_block(self._load(), "comic_page"))
        assert "Core Aesthetic" in joined
        assert "Vintage longform magazine editorial" in joined
        # The canonical block's own "Subjects" sentence is part of the
        # generation-ready prompt itself, not pre-block commentary — it must
        # survive extraction even though its wording overlaps with the
        # harmful pre-block essay's theme.
        assert "People are secondary and often absent" in joined

    @pytest.mark.parametrize("kind", ALL_KINDS)
    def test_every_kind_drops_the_pre_block_commentary(self, kind):
        joined = "\n".join(build_style_block(self._load(), kind))
        assert "Typography as authority" not in joined
        assert "People often seen" not in joined
