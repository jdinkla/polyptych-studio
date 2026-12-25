"""Drift tests for the options catalog (``polyptych.server.options``).

The options payload is what the SPA renders its selectors from. It must stay in
sync with three sources of truth:

* ``image-presets.yaml`` (repo root) — image preset names/settings
* ``pipeline-presets.yaml`` (repo root) — per-pipeline behavior presets
* the argparse subparsers in ``polyptych.cli`` — per-pipeline capability flags
  (``supports_variants``, subcommand verbs)

Any divergence should fail here rather than surfacing as a broken UI control or
a subprocess that argparse rejects.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

from polyptych.ref_utils import find_style_exemplar
from polyptych.server.options import (
    PIPELINES,
    REPO_ROOT,
    _find_thumbnail,
    get_options,
    image_preset_names,
    pipeline_preset_names,
    subcommand_for,
    validate_style_path,
)


@pytest.fixture(autouse=True)
def _clear_options_cache() -> Iterator[None]:
    """get_options is lru_cached; clear it so each test reads fresh state."""
    get_options.cache_clear()
    yield
    get_options.cache_clear()


def _load_yaml(name: str) -> dict:
    with (REPO_ROOT / name).open() as f:
        return yaml.safe_load(f) or {}


# --------------------------------------------------------------------------- #
# image-presets.yaml <-> options
# --------------------------------------------------------------------------- #


def test_image_presets_match_yaml() -> None:
    raw = _load_yaml("image-presets.yaml")
    by_name = {p["name"]: p["settings"] for p in get_options()["imagePresets"]}
    assert by_name == {k: v for k, v in raw.items() if isinstance(v, dict)}


# --------------------------------------------------------------------------- #
# pipeline-presets.yaml <-> options
# --------------------------------------------------------------------------- #


def test_pipeline_presets_match_yaml() -> None:
    raw = _load_yaml("pipeline-presets.yaml")
    expected = {
        pipeline: set(presets or {})
        for pipeline, presets in raw.items()
        if isinstance(presets, dict)
    }
    options = get_options()["pipelinePresets"]
    actual = {
        pipeline: {p["name"] for p in plist} for pipeline, plist in options.items()
    }
    assert actual == expected


# --------------------------------------------------------------------------- #
# PIPELINES capability table <-> real CLI argparse
# --------------------------------------------------------------------------- #


def _build_cli_parser() -> argparse.ArgumentParser:
    """Reconstruct the real CLI parser by capturing it from cli.main().

    cli.main builds the parser inline and calls parse_args(); we intercept
    parse_args to grab ``self`` (the fully built top-level parser) and abort.
    """
    import sys

    from polyptych import cli

    captured: dict = {}
    real_parse_args = argparse.ArgumentParser.parse_args

    def grab(self, *a, **k):  # noqa: ANN001, ANN002, ANN003
        captured["parser"] = self
        raise SystemExit(0)

    argparse.ArgumentParser.parse_args = grab
    old_argv = sys.argv
    sys.argv = ["polyptych"]
    try:
        cli.main()
    except SystemExit:
        pass
    finally:
        argparse.ArgumentParser.parse_args = real_parse_args
        sys.argv = old_argv
    return captured["parser"]


def _subparser_options(parser: argparse.ArgumentParser, subcommand: str):
    """Return (option_strings_set, {dest: action}) for a subcommand."""
    subparsers_action = next(
        a for a in parser._actions if isinstance(a, argparse._SubParsersAction)
    )
    sub = subparsers_action.choices[subcommand]
    flags: set[str] = set()
    actions = {}
    for action in sub._actions:
        flags.update(action.option_strings)
        actions[action.dest] = action
    return flags, actions


@pytest.fixture(scope="module")
def cli_parser() -> argparse.ArgumentParser:
    return _build_cli_parser()


def test_subcommands_exist_in_cli(cli_parser: argparse.ArgumentParser) -> None:
    subparsers_action = next(
        a for a in cli_parser._actions if isinstance(a, argparse._SubParsersAction)
    )
    cli_subcommands = set(subparsers_action.choices)
    for p in PIPELINES:
        assert p["subcommand"] in cli_subcommands, (
            f"options.py pipeline '{p['name']}' maps to subcommand "
            f"'{p['subcommand']}' which the CLI does not define"
        )
        assert subcommand_for(p["name"]) == p["subcommand"]


def test_supports_variants_matches_cli(cli_parser: argparse.ArgumentParser) -> None:
    """supports_variants must equal whether the subparser defines --variants."""
    for p in PIPELINES:
        flags, _ = _subparser_options(cli_parser, p["subcommand"])
        has_variants = "--variants" in flags
        assert p["supports_variants"] == has_variants, (
            f"options.py says {p['name']}.supports_variants="
            f"{p['supports_variants']} but the CLI {p['subcommand']} subparser "
            f"{'has' if has_variants else 'has no'} --variants"
        )


def test_providers_match_cli(cli_parser: argparse.ArgumentParser) -> None:
    """options PROVIDERS must equal the CLI --provider choices."""
    from polyptych.server.options import PROVIDERS

    _, actions = _subparser_options(cli_parser, "deck")
    cli_choices = list(actions["provider"].choices or [])
    assert PROVIDERS == cli_choices


def test_aspect_ratios_match_cli(cli_parser: argparse.ArgumentParser) -> None:
    from polyptych.server.options import ASPECT_RATIOS

    _, actions = _subparser_options(cli_parser, "deck")
    assert ASPECT_RATIOS == list(actions["aspect_ratio"].choices or [])


def test_qualities_match_cli(cli_parser: argparse.ArgumentParser) -> None:
    from polyptych.server.options import QUALITIES

    _, actions = _subparser_options(cli_parser, "deck")
    assert QUALITIES == list(actions["quality"].choices or [])


# --------------------------------------------------------------------------- #
# validation helpers
# --------------------------------------------------------------------------- #


def test_validation_helpers_read_from_options() -> None:
    opts = get_options()
    assert image_preset_names() == {p["name"] for p in opts["imagePresets"]}
    assert pipeline_preset_names("slide") == {
        p["name"] for p in opts["pipelinePresets"]["slide"]
    }
    assert pipeline_preset_names("does-not-exist") == set()


def test_validate_style_path_accepts_in_tree() -> None:
    styles = get_options()["styles"]
    assert styles
    path = styles[0]["path"]
    assert validate_style_path(path) == path


@pytest.mark.parametrize(
    "evil",
    [
        "../x",
        "prompts/style-transfer/../../secrets.md",
        "/etc/passwd",
        "prompts/style-transfer/../pyproject.toml",
        "../prompts/style-transfer/anime/anime-dark.md",
        "prompts/providers/gemini.md",
    ],
)
def test_validate_style_path_rejects_escapes(evil: str) -> None:
    with pytest.raises(ValueError):
        validate_style_path(evil)


# --- style-chooser thumbnails ------------------------------------------------


def _preset(tmp_path: Path) -> Path:
    md = tmp_path / "demo.md"
    md.write_text("# demo style")
    return md


def test_find_thumbnail_none_when_absent(tmp_path: Path) -> None:
    assert _find_thumbnail(_preset(tmp_path)) is None


def test_find_thumbnail_prefers_thumb_variant(tmp_path: Path) -> None:
    """A dedicated ``.thumb.webp`` preview wins over a plain exemplar sibling."""
    md = _preset(tmp_path)
    (md.parent / "demo.png").write_bytes(b"plain-exemplar")
    thumb = md.parent / "demo.thumb.webp"
    thumb.write_bytes(b"preview")
    assert _find_thumbnail(md) == thumb


def test_find_thumbnail_falls_back_to_plain_exemplar(tmp_path: Path) -> None:
    """When no ``.thumb.*`` preview exists, a real exemplar still shows."""
    md = _preset(tmp_path)
    plain = md.parent / "demo.jpg"
    plain.write_bytes(b"plain-exemplar")
    assert _find_thumbnail(md) == plain


def test_thumb_preview_is_decoupled_from_generation_exemplar(tmp_path: Path) -> None:
    """The invariant that makes previews safe: a ``.thumb.webp`` is shown by the
    chooser but is NEVER picked up as a generation reference image (only the
    plain ``<name>.<ext>`` sibling is an exemplar)."""
    md = _preset(tmp_path)
    (md.parent / "demo.thumb.webp").write_bytes(b"preview")
    assert _find_thumbnail(md) == md.parent / "demo.thumb.webp"
    assert find_style_exemplar(md) is None


def test_shipped_presets_all_have_thumbnails() -> None:
    """Every style-transfer preset ships a preview for the chooser."""
    styles = get_options()["styles"]
    missing = [s["name"] for s in styles if s["thumbnail"] is None]
    assert not missing, f"presets without a thumbnail: {missing}"


@pytest.mark.parametrize("quality", ["xhigh", "max"])
def test_image_25_job_options(quality: str) -> None:
    from polyptych.server.models import JobConfig

    config = JobConfig(
        pipeline="infographic", imagePreset="sunburst-high", quality=quality
    )
    assert config.quality == quality
