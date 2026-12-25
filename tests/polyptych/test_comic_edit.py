"""The comic pipeline's ``edit`` step: changing finished pages."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from polyptych import presets
from polyptych.cli import build_parser, main
from polyptych.run_config import ComicRunConfig

from .mock_client import MockImageClient


class _EditClient(MockImageClient):
    """Records what it is sent; fails for prompts that contain "FAIL"."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, list[bytes], dict]] = []

    def generate_image_with_references(
        self, prompt, reference_images: list[Path], output_dir: Path, **kwargs
    ) -> Path:
        self.calls.append(
            (prompt.full_prompt, [p.read_bytes() for p in reference_images], kwargs)
        )
        if "FAIL" in prompt.full_prompt:
            raise RuntimeError("boom")
        return self.generate_image(prompt, output_dir, **kwargs)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> _EditClient:
    client = _EditClient()
    monkeypatch.setattr(
        "polyptych.pipeline.SlidePipeline._make_image_client",
        lambda self, provider: client,
    )
    return client


@pytest.fixture
def comic(tmp_path: Path) -> Path:
    """A finished two-page comic without its task files, which edit never reads."""
    (tmp_path / "story.md").write_text("A story.")
    out = tmp_path / "out"
    (out / "images").mkdir(parents=True)
    for n in (1, 2):
        (out / "images" / f"page-00{n}.jpg").write_bytes(f"original {n}".encode())
    (out / "manifest.yaml").write_text(
        "image_provider: gemini\nimage_model: some-model\nimage_size: 2K\n"
        "aspect_ratio: '3:4'\n"
    )
    return out


def _edit(comic: Path, *flags: str) -> int:
    story = str(comic.parent / "story.md")
    argv = ["polyptych", "comic", story, "--output-dir", str(comic), *flags]
    with patch("sys.argv", argv):
        return main()


def test_edits_only_the_named_page_and_keeps_the_previous_one(comic, client, capsys):
    manifest = (comic / "manifest.yaml").read_text()

    assert _edit(comic, "--edit", "2: Remove the hat; it's gone.") == 0

    assert "Starting from scratch" not in capsys.readouterr().out

    ((prompt, references, settings),) = client.calls
    assert "Remove the hat; it's gone." in prompt
    assert references == [b"original 2"]
    assert (settings["model"], settings["size"]) == ("some-model", "2K")

    images = comic / "images"
    assert sorted(p.name for p in images.iterdir()) == ["page-001.jpg", "page-002.png"]
    assert (images / "page-001.jpg").read_bytes() == b"original 1"
    assert (comic / "page-history" / "page-002.v1.jpg").read_bytes() == b"original 2"
    (entry,) = yaml.safe_load((comic / "page-edits.yaml").read_text())["edits"]
    assert entry["page_number"] == 2
    assert entry["instructions"] == ["Remove the hat; it's gone."]
    assert entry["previous"] == "page-history/page-002.v1.jpg"
    assert (comic / "manifest.yaml").read_text() == manifest
    assert not list(comic.glob(".edit-*"))


def test_repeated_edits_number_the_history(comic, client):
    _edit(comic, "--edit", "1: First.")
    _edit(comic, "--edit", "1: Second.")

    history = {p.name for p in (comic / "page-history").iterdir()}
    assert history == {"page-001.v1.jpg", "page-001.v2.png"}
    log = yaml.safe_load((comic / "page-edits.yaml").read_text())["edits"]
    assert [e["instructions"] for e in log] == [["First."], ["Second."]]


def test_instructions_for_one_page_go_out_in_one_call(comic, client):
    _edit(comic, "--edit", "1: No hat.", "--edit", "1: No candle.")

    ((prompt, _, _),) = client.calls
    assert "- No hat.\n- No candle." in prompt


@pytest.mark.parametrize("concurrency", ["1", "2"])
def test_failed_edit_leaves_the_page_alone(comic, client, concurrency, capsys):
    code = _edit(
        comic, "--edit", "1: FAIL", "--edit", "2: Fix.", "--concurrency", concurrency
    )

    assert code == 1
    assert "Repeat --edit for the failed pages only" in capsys.readouterr().err
    assert (comic / "images" / "page-001.jpg").read_bytes() == b"original 1"
    assert {p.name for p in (comic / "page-history").iterdir()} == {"page-002.v1.jpg"}
    log = yaml.safe_load((comic / "page-edits.yaml").read_text())["edits"]
    assert [e["page_number"] for e in log] == [2]


@pytest.mark.parametrize(
    ("flags", "message"),
    [
        (["--edit", "1: Fix.", "--edit", "9: Fix."], "Page 9 has no image"),
        (["--edit", "remove the hat"], "Expected 'PAGE: INSTRUCTION'"),
        (["--from", "edit"], "needs at least one --edit"),
        (["--edit", "1: Fix.", "--provider", "xai"], "xai does not accept images"),
        (["--edit", "1: Fix.", "--skip-images"], "exclude each other"),
    ],
)
def test_bad_requests_cost_nothing(comic, client, flags, message, capsys):
    assert _edit(comic, *flags) == 1
    assert message in capsys.readouterr().err
    assert client.calls == []


def test_explicit_from_runs_the_steps_before_the_edit(comic):
    args = build_parser().parse_args(
        ["comic", "s.md", "--from", "images", "--edit", "1: Fix."]
    )
    presets.apply_presets(
        args, pipeline="comic", image_preset=None, pipeline_preset=None
    )
    config = ComicRunConfig.from_namespace(args, from_step="images")
    assert (config.from_step, config.to_step) == ("images", "edit")


def test_image_flag_replaces_the_settings_of_the_last_run(comic, client):
    _edit(comic, "--edit", "1: Fix.", "--size", "1K")

    ((_, _, settings),) = client.calls
    assert settings["size"] == "1K"
    assert settings["model"] != "some-model"
