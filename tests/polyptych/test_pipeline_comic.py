"""End-to-end-ish tests for SlidePipeline.run_comic_pipeline.

Uses MockTextClient + MockImageClient to drive the comic pipeline without
touching any real provider. Covers: k1→k2→k3→prompts ordering, deterministic
page-prompt assembly (verbatim lettering), output-file naming, manifest
content, skip-images, and resume logic.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from polyptych.model_config import ModelConfig
from polyptych.models import (
    ComicBalloon,
    ComicBeat,
    ComicDialogue,
    ComicKeySequence,
    ComicPage,
    ComicPanel,
    ComicPanelScript,
    ComicReaderReport,
    Prop,
    TaskK0Output,
    TaskK1Output,
    TaskK2Output,
    TaskK3Output,
    TaskKcCritique,
)
from polyptych.pipeline import COMIC_OUTPUT_FILES, SlidePipeline
from polyptych.pipeline_comic import _character_brief, _surface_rules
from polyptych.cross_validate import comic_findings, lint_comic_script
from polyptych.run_config import ComicRunConfig

from .comic_factories import make_a0_output, make_location
from .mock_client import MockImageClient

# A balloon line we can assert reaches the page prompt verbatim.
_HOLMES_LINE = "It is the man with the twisted lip."


@pytest.fixture
def comic_model_config() -> ModelConfig:
    """Minimal config resolving every comic + reused entity task to a stub model."""
    return ModelConfig(
        providers={"gemini": {"fast": "test-model", "thinking": "test-model"}},
        tasks={
            t: "thinking"
            for t in ("a0", "k0", "k1", "k2", "k3", "kc_read", "kc_review", "kc_refine")
        },
        max_output_tokens={
            t: 16000
            for t in ("a0", "k0", "k1", "k2", "k3", "kc_read", "kc_review", "kc_refine")
        },
        thinking_budget={},
    )


def _k1() -> TaskK1Output:
    return TaskK1Output(
        title="The Man with the Twisted Lip",
        logline="A detective unmasks a beggar.",
        setting_summary="Victorian London, gaslit and foggy.",
        total_beats=2,
        beats=[
            ComicBeat(
                beat_number=1,
                summary="Holmes studies the case at his desk.",
                visual_focus="Holmes' hand frozen over a letter",
                location="Office",
                characters=["Alice"],
                dialogue=[],
                dramatic_weight="normal",
                paragraph_refs=[1],
            ),
            ComicBeat(
                beat_number=2,
                summary="Holmes names the culprit.",
                visual_focus="recognition on Holmes' face",
                location="Office",
                characters=["Alice"],
                dialogue=[
                    ComicDialogue(speaker="Alice", line=_HOLMES_LINE, delivery="normal")
                ],
                dramatic_weight="climax",
                paragraph_refs=[5],
            ),
        ],
    )


def _k0() -> TaskK0Output:
    return TaskK0Output(
        recommended_beat_count=2,
        reasoning="A short single-scene vignette.",
        story_scale="short_story",
        key_sequences=[
            ComicKeySequence(
                sequence="Holmes studies the case",
                importance="essential",
                beat_budget=1,
            ),
            ComicKeySequence(
                sequence="Alice unmasks the beggar",
                importance="essential",
                beat_budget=1,
            ),
        ],
        estimated_pages=1,
    )


def _k2() -> TaskK2Output:
    return TaskK2Output(
        total_pages=1,
        pages=[
            ComicPage(
                page_number=1,
                layout="2-tier: wide top + close-up bottom",
                panel_count=2,
                narrative_function="setup then reveal",
                page_turn_reveal=True,
                panels=[
                    ComicPanel(
                        panel_number=1,
                        beat_ref=1,
                        shot_size="establishing",
                        emphasis="large",
                        purpose="establish the office",
                    ),
                    ComicPanel(
                        panel_number=2,
                        beat_ref=2,
                        shot_size="close_up",
                        emphasis="medium",
                        purpose="the reveal",
                    ),
                ],
            )
        ],
    )


def _k3() -> TaskK3Output:
    return TaskK3Output(
        total_panels=2,
        panels=[
            ComicPanelScript(
                page_number=1,
                panel_number=1,
                beat_ref=1,
                shot_description="Wide shot of a lamp-lit office, Alice at the desk.",
                characters=["Alice"],
                location="Office",
                mood="tense",
                balloons=[],
                sfx=[],
            ),
            ComicPanelScript(
                page_number=1,
                panel_number=2,
                beat_ref=2,
                shot_description="Close on Alice's face, eyes sharp with recognition.",
                characters=["Alice"],
                location="Office",
                mood="triumphant",
                balloons=[
                    ComicBalloon(
                        speaker="Alice",
                        kind="speech",
                        text=_HOLMES_LINE,
                        reading_order=1,
                        placement_hint="top-left",
                    )
                ],
                sfx=[],
            ),
        ],
    )


def _register_text(mock_client) -> None:
    mock_client.register_structured("a0", make_a0_output())
    mock_client.register_structured("k0", _k0())
    mock_client.register_structured("k1", _k1())
    mock_client.register_structured("k2", _k2())
    mock_client.register_structured("k3", _k3())
    # The KC comprehension critique runs by default (skip_critique=False). Register
    # a clean (no-findings) two-stage critique so the default pipeline path passes
    # through it without a refine. Dedicated kc coverage lives in
    # test_comic_critique.py.
    mock_client.register_structured(
        "kc_read",
        ComicReaderReport(understood_synopsis="clear", items=[]),
        repeat=True,
    )
    mock_client.register_structured(
        "kc_review",
        TaskKcCritique(synopsis="clear", overall_assessment="clean", findings=[]),
        repeat=True,
    )


def _k2_multi(n_pages: int) -> TaskK2Output:
    """An n-page breakdown (one panel per page) for concurrency tests."""
    return TaskK2Output(
        total_pages=n_pages,
        pages=[
            ComicPage(
                page_number=i,
                layout="splash",
                panel_count=1,
                narrative_function=f"page {i}",
                page_turn_reveal=False,
                panels=[
                    ComicPanel(
                        panel_number=1,
                        beat_ref=1,
                        shot_size="establishing",
                        emphasis="large",
                        purpose=f"page {i}",
                    )
                ],
            )
            for i in range(1, n_pages + 1)
        ],
    )


def _k3_multi(n_pages: int) -> TaskK3Output:
    """An n-panel script (one panel per page) matching :func:`_k2_multi`."""
    return TaskK3Output(
        total_panels=n_pages,
        panels=[
            ComicPanelScript(
                page_number=i,
                panel_number=1,
                beat_ref=1,
                shot_description=f"Wide shot of the office, page {i}.",
                characters=["Alice"],
                location="Office",
                mood="tense",
                balloons=[],
                sfx=[],
            )
            for i in range(1, n_pages + 1)
        ],
    )


def _register_text_pages(mock_client, n_pages: int) -> None:
    """Like :func:`_register_text` but with an n-page K2/K3 breakdown."""
    mock_client.register_structured("a0", make_a0_output())
    mock_client.register_structured("k0", _k0())
    mock_client.register_structured("k1", _k1())
    mock_client.register_structured("k2", _k2_multi(n_pages))
    mock_client.register_structured("k3", _k3_multi(n_pages))
    mock_client.register_structured(
        "kc_read",
        ComicReaderReport(understood_synopsis="clear", items=[]),
        repeat=True,
    )
    mock_client.register_structured(
        "kc_review",
        TaskKcCritique(synopsis="clear", overall_assessment="clean", findings=[]),
        repeat=True,
    )


def _page_prompt(page_number: int, extra: str = "") -> dict:
    """A minimal page-prompt dict as _build_comic_page_prompts would emit."""
    return {
        "page_number": page_number,
        "layout": "splash",
        "characters_in_frame": ["Alice"],
        "locations": ["Office"],
        "reference_images": [],
        "full_prompt": f"Comic page {page_number}.{extra}",
    }


class _FailOnMarkerImageClient(MockImageClient):
    """MockImageClient that raises for the page whose prompt carries a marker."""

    def __init__(self, marker: str) -> None:
        super().__init__()
        self._marker = marker

    def generate_image(self, prompt, output_dir: Path, **kwargs) -> Path:
        if self._marker in getattr(prompt, "full_prompt", ""):
            raise RuntimeError("boom: image provider rejected this page")
        return super().generate_image(prompt, output_dir, **kwargs)


def _build_pipeline(
    tmp_path: Path, source_text: str, mc: ModelConfig, mock_client
) -> SlidePipeline:
    source_file = tmp_path / "source.md"
    source_file.write_text(source_text)
    output_dir = tmp_path / "output"
    pipeline = SlidePipeline(
        source_path=source_file,
        output_dir=output_dir,
        model_config=mc,
        text_provider="gemini",
        text_fallback=["none"],
    )
    pipeline.text_client = mock_client
    return pipeline


class TestRunComicPipeline:
    def test_runs_k1_k2_k3_then_assembles_page_prompts(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        _register_text(mock_client)
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )

        pipeline.run_comic_pipeline(
            ComicRunConfig(provider="gemini", skip_refs=True, skip_images=True)
        )

        # All three comic task YAMLs exist.
        for step in ("k1", "k2", "k3"):
            assert (pipeline.output_dir / COMIC_OUTPUT_FILES[step]).is_file()

        # One page prompt was assembled.
        page_prompt = pipeline.output_dir / "prompts" / "page-001-prompt.yaml"
        assert page_prompt.is_file()

        # Lettering reaches the prompt verbatim, and once: a line listed twice is
        # an invitation to letter it twice.
        data = yaml.safe_load(page_prompt.read_text())
        assert data["page_number"] == 1
        assert data["full_prompt"].count(_HOLMES_LINE) == 1
        assert "2-tier" in data["full_prompt"]
        # Panel framing/rendering defers to the chosen STYLE rather than
        # asserting a conventional comic-book look, so abstract or borderless
        # styles aren't suppressed by the prompt scaffold.
        assert "STYLE:" in data["full_prompt"]
        assert "follow the STYLE" in data["full_prompt"]
        assert "Authentic comic-book page" not in data["full_prompt"]
        # Character present on the page is tracked for ref lookup.
        assert "Alice" in data["characters_in_frame"]

        # Manifest captures the pipeline name.
        manifest = yaml.safe_load((pipeline.output_dir / "manifest.yaml").read_text())
        assert manifest["pipeline"] == "comic"
        assert manifest["skip_refs"] is True

    def test_page_prompt_carries_anti_photoreal_style_guard(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        # a bare "STYLE: {style}" dump let photo-styled presets render
        # whole pages as photo-comics. The page prompt must frame the style with
        # the shared anti-photoreal directive, strip the machine-facing
        # technique block, and carry the negatives in the prompt text (the
        # generation_notes copy never reaches any provider).
        _register_text(mock_client)
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )
        style_file = tmp_path / "photo-noir.md"
        style_file.write_text(
            "Photographic realism with subtle film grain.\n"
            '"This was photographed, not designed."\n\n'
            "**Allowed Rendering Techniques**\n- `emotional_weather`\n"
        )

        pipeline.run_comic_pipeline(
            ComicRunConfig(
                provider="gemini",
                skip_refs=True,
                skip_images=True,
                style_prompt_path=str(style_file),
            )
        )

        page_prompt = pipeline.output_dir / "prompts" / "page-001-prompt.yaml"
        data = yaml.safe_load(page_prompt.read_text())
        full = data["full_prompt"]
        assert "PRIMARY DIRECTIVE" in full
        assert "hand-DRAWN comic-book page" in full
        assert "NOT a photograph" in full
        assert "Photographic realism with subtle film grain." in full
        # Technique tail stripped before inlining.
        assert "emotional_weather" not in full
        # Negatives folded into the prompt text, not just generation_notes.
        assert "AVOID: watermark" in full
        assert "garbled text" in full

    def test_k0_count_and_coverage_reach_k1_prompt(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        """K0 runs first and its recommended count + key-sequence checklist are
        injected into K1's prompt, so the beat selection is sized to the source
        instead of compressing it."""
        _register_text(mock_client)
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )

        pipeline.run_comic_pipeline(
            ComicRunConfig(provider="gemini", skip_refs=True, skip_images=True)
        )

        # K0 ran and persisted its estimate.
        assert (pipeline.output_dir / COMIC_OUTPUT_FILES["k0"]).is_file()

        # The target count and every key sequence (with its beat budget and
        # reading-order number) reach K1's actual prompt.
        k1_prompt = mock_client.last_call("k1")["prompt"]
        assert "Target (from K0)" in k1_prompt
        assert "approximately **2 beats**" in k1_prompt
        assert "1. [1] Holmes studies the case (essential)" in k1_prompt
        assert "2. [1] Alice unmasks the beggar (essential)" in k1_prompt

    def test_target_beats_override_skips_k0_estimation(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        """An explicit --target-beats wins and skips K0."""
        _register_text(mock_client)
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )

        pipeline.run_comic_pipeline(
            ComicRunConfig(
                provider="gemini",
                skip_refs=True,
                skip_images=True,
                target_beats=42,
            )
        )

        # K0 was NOT called; the override sized K1 directly.
        assert mock_client.call_count("structured:k0") == 0
        assert not (pipeline.output_dir / COMIC_OUTPUT_FILES["k0"]).is_file()
        k1_prompt = mock_client.last_call("k1")["prompt"]
        assert "approximately **42 beats**" in k1_prompt

    def test_skip_images_does_not_call_image_client(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        _register_text(mock_client)
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )

        called = {"count": 0}

        def _track(_provider):
            called["count"] += 1
            return MockImageClient()

        with patch.object(pipeline, "_make_image_client", side_effect=_track):
            pipeline.run_comic_pipeline(
                ComicRunConfig(provider="gemini", skip_refs=True, skip_images=True)
            )

        assert called["count"] == 0
        assert list((pipeline.output_dir / "images").glob("page-*")) == []

    def test_generates_one_image_per_page(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        _register_text(mock_client)
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )

        with patch.object(
            pipeline, "_make_image_client", return_value=MockImageClient()
        ):
            pipeline.run_comic_pipeline(
                ComicRunConfig(provider="gemini", skip_refs=True, skip_images=False)
            )

        images = list((pipeline.output_dir / "images").glob("page-001.*"))
        assert len(images) == 1

    def test_invalid_from_step_raises(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )
        with pytest.raises(ValueError, match="Invalid from_step"):
            pipeline.run_comic_pipeline(ComicRunConfig(from_step="bogus"))

    def test_resume_from_k2_loads_k1_without_recalling_it(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )
        # Pre-write a0 + k1 so resuming from k2 has its dependency on disk.
        pipeline._save_yaml(make_a0_output().model_dump(), COMIC_OUTPUT_FILES["a0"])
        pipeline._save_yaml(_k1().model_dump(), COMIC_OUTPUT_FILES["k1"])

        mock_client.register_structured("k2", _k2())
        mock_client.register_structured("k3", _k3())

        pipeline.run_comic_pipeline(
            ComicRunConfig(
                provider="gemini", from_step="k2", to_step="k3", skip_images=True
            )
        )

        # k1 loaded from disk, not regenerated; k2 + k3 ran once each.
        assert mock_client.call_count("structured:k1") == 0
        assert mock_client.call_count("structured:k2") == 1
        assert mock_client.call_count("structured:k3") == 1

    def test_resume_from_refs_reuses_existing_text_outputs(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        """Resuming at refs must not re-run the LLM over existing k1/k2/k3."""
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )
        # Pre-write all text outputs; tag k1 so we can detect an overwrite.
        sentinel = _k1().model_copy(update={"title": "SENTINEL — keep me"})
        pipeline._save_yaml(make_a0_output().model_dump(), COMIC_OUTPUT_FILES["a0"])
        pipeline._save_yaml(sentinel.model_dump(), COMIC_OUTPUT_FILES["k1"])
        pipeline._save_yaml(_k2().model_dump(), COMIC_OUTPUT_FILES["k2"])
        pipeline._save_yaml(_k3().model_dump(), COMIC_OUTPUT_FILES["k3"])
        _register_text(mock_client)

        pipeline.run_comic_pipeline(
            ComicRunConfig(
                provider="gemini",
                from_step="refs",
                to_step="k3",
                skip_refs=True,
                skip_images=True,
            )
        )

        # No text task was re-run by the LLM...
        assert mock_client.call_count("structured:k1") == 0
        assert mock_client.call_count("structured:k2") == 0
        assert mock_client.call_count("structured:k3") == 0
        # ...and the existing k1 on disk is untouched (not overwritten).
        k1_on_disk = yaml.safe_load(
            (pipeline.output_dir / COMIC_OUTPUT_FILES["k1"]).read_text()
        )
        assert k1_on_disk["title"] == "SENTINEL — keep me"

    def test_force_regenerates_existing_text_outputs(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        """--force overrides reuse and re-runs the in-range text steps."""
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )
        sentinel = _k1().model_copy(update={"title": "SENTINEL — overwrite me"})
        pipeline._save_yaml(make_a0_output().model_dump(), COMIC_OUTPUT_FILES["a0"])
        pipeline._save_yaml(sentinel.model_dump(), COMIC_OUTPUT_FILES["k1"])
        pipeline._save_yaml(_k2().model_dump(), COMIC_OUTPUT_FILES["k2"])
        pipeline._save_yaml(_k3().model_dump(), COMIC_OUTPUT_FILES["k3"])
        _register_text(mock_client)

        pipeline.run_comic_pipeline(
            ComicRunConfig(
                provider="gemini",
                from_step="k1",
                to_step="k3",
                skip_images=True,
                force=True,
            )
        )

        # Each in-range step was regenerated exactly once...
        assert mock_client.call_count("structured:k1") == 1
        assert mock_client.call_count("structured:k2") == 1
        assert mock_client.call_count("structured:k3") == 1
        # ...and the sentinel k1 was overwritten by the fresh output.
        k1_on_disk = yaml.safe_load(
            (pipeline.output_dir / COMIC_OUTPUT_FILES["k1"]).read_text()
        )
        assert k1_on_disk["title"] == "The Man with the Twisted Lip"

    def test_force_from_refs_does_not_regenerate_script_branch(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        """--force scoped to refs rebuilds the reference sheets only; the
        independent k1/k2/k3 LLM tasks must be reused, not re-run. Regression
        test for `--from refs --force` sweeping the whole refs..images range."""
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )
        sentinel = _k1().model_copy(update={"title": "SENTINEL — keep me"})
        pipeline._save_yaml(make_a0_output().model_dump(), COMIC_OUTPUT_FILES["a0"])
        pipeline._save_yaml(sentinel.model_dump(), COMIC_OUTPUT_FILES["k1"])
        pipeline._save_yaml(_k2().model_dump(), COMIC_OUTPUT_FILES["k2"])
        pipeline._save_yaml(_k3().model_dump(), COMIC_OUTPUT_FILES["k3"])
        _register_text(mock_client)

        # skip_refs avoids the image client; the point is that --force does NOT
        # cascade past the refs branch into the script tasks.
        pipeline.run_comic_pipeline(
            ComicRunConfig(
                provider="gemini",
                from_step="refs",
                to_step="k3",
                skip_refs=True,
                skip_images=True,
                force=True,
            )
        )

        # No script task was re-run despite --force...
        assert mock_client.call_count("structured:k1") == 0
        assert mock_client.call_count("structured:k2") == 0
        assert mock_client.call_count("structured:k3") == 0
        # ...and the existing k1 on disk is untouched.
        k1_on_disk = yaml.safe_load(
            (pipeline.output_dir / COMIC_OUTPUT_FILES["k1"]).read_text()
        )
        assert k1_on_disk["title"] == "SENTINEL — keep me"


def _k3_two_locations() -> TaskK3Output:
    """A one-page, two-panel script whose panels sit in two different A0 locations."""
    return TaskK3Output(
        total_panels=2,
        panels=[
            ComicPanelScript(
                page_number=1,
                panel_number=1,
                beat_ref=1,
                shot_description="Wide shot of the lamp-lit office.",
                characters=["Alice"],
                location="Office",
                mood="tense",
                balloons=[],
                sfx=[],
            ),
            ComicPanelScript(
                page_number=1,
                panel_number=2,
                beat_ref=2,
                shot_description="Cut to the rain-slicked street outside.",
                characters=["Alice"],
                location="Street",
                mood="tense",
                balloons=[],
                sfx=[],
            ),
        ],
    )


class TestComicPromptAssemblyHardening:
    """Multi-location pages, unknown names and script limits at assembly."""

    def test_multi_location_page_lists_all_locations(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        # A0 knows both locations the page's panels move between.
        a0 = make_a0_output(
            locations=[make_location(name="Office"), make_location(name="Street")]
        )
        mock_client.register_structured("a0", a0)
        mock_client.register_structured("k0", _k0())
        mock_client.register_structured("k1", _k1())
        mock_client.register_structured("k2", _k2())
        mock_client.register_structured("k3", _k3_two_locations())
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )

        pipeline.run_comic_pipeline(
            ComicRunConfig(
                provider="gemini",
                skip_refs=True,
                skip_images=True,
                skip_critique=True,
            )
        )

        data = yaml.safe_load(
            (pipeline.output_dir / "prompts" / "page-001-prompt.yaml").read_text()
        )
        assert data["locations"] == ["Office", "Street"]

    def test_unknown_k3_character_warns_once_deduped(
        self, tmp_path, source_text, comic_model_config, mock_client, capsys
    ):
        # K3 names "The Ghost" in two panels; A0 only extracted Alice/Office.
        k3 = TaskK3Output(
            total_panels=2,
            panels=[
                ComicPanelScript(
                    page_number=1,
                    panel_number=1,
                    beat_ref=1,
                    shot_description="Alice and a shadowy figure.",
                    characters=["Alice", "The Ghost"],
                    location="Office",
                    mood="",
                    balloons=[],
                    sfx=[],
                ),
                ComicPanelScript(
                    page_number=1,
                    panel_number=2,
                    beat_ref=2,
                    shot_description="The figure steps closer.",
                    characters=["The Ghost"],
                    location="Office",
                    mood="",
                    balloons=[],
                    sfx=[],
                ),
            ],
        )
        mock_client.register_structured("a0", make_a0_output())
        mock_client.register_structured("k0", _k0())
        mock_client.register_structured("k1", _k1())
        mock_client.register_structured("k2", _k2())
        mock_client.register_structured("k3", k3)
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )

        pipeline.run_comic_pipeline(
            ComicRunConfig(
                provider="gemini",
                skip_refs=True,
                skip_images=True,
                skip_critique=True,
            )
        )

        out = capsys.readouterr().out
        # Deduped: one warning for the name, naming both offending panels.
        assert out.count("character 'The Ghost' is not in a0") == 1
        assert "1.1, 1.2" in out
        # A known character never warns.
        assert "character 'Alice'" not in out

    def test_run_logs_lint_warning_for_overlong_balloon(
        self, tmp_path, source_text, comic_model_config, mock_client, capsys
    ):
        # Wiring check: an over-long balloon surfaces as a warning during a run.
        long_line = " ".join(["fog"] * 20)  # 20 words > 18
        k3 = _k3()
        k3.panels[1].balloons[0].text = long_line
        mock_client.register_structured("a0", make_a0_output())
        mock_client.register_structured("k0", _k0())
        mock_client.register_structured("k1", _k1())
        mock_client.register_structured("k2", _k2())
        mock_client.register_structured("k3", k3)
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )

        pipeline.run_comic_pipeline(
            ComicRunConfig(
                provider="gemini",
                skip_refs=True,
                skip_images=True,
                skip_critique=True,
            )
        )

        out = capsys.readouterr().out
        assert "20 words" in out
        assert "limit 18" in out


class TestLintComicScript:
    """Pure K3 lint: warns on the three craft-limit violations, silent when clean."""

    def _page_of_n_panels(self, n: int) -> ComicPage:
        return ComicPage(
            page_number=1,
            layout="dense grid",
            panel_count=n,
            narrative_function="montage",
            panels=[
                ComicPanel(
                    panel_number=i,
                    beat_ref=1,
                    shot_size="medium",
                    emphasis="medium",
                    purpose="beat",
                )
                for i in range(1, n + 1)
            ],
        )

    def test_flags_each_of_the_three_violations(self):
        k2 = TaskK2Output(total_pages=1, pages=[self._page_of_n_panels(10)])
        long_text = " ".join(["word"] * 19)  # 19 words > 18
        k3 = TaskK3Output(
            total_panels=1,
            panels=[
                ComicPanelScript(
                    page_number=1,
                    panel_number=1,
                    beat_ref=1,
                    shot_description="crowded panel",
                    characters=["Alice"],
                    location="Office",
                    balloons=[
                        ComicBalloon(kind="speech", text=long_text, reading_order=1),
                        ComicBalloon(kind="speech", text="short", reading_order=2),
                        ComicBalloon(kind="speech", text="short", reading_order=3),
                        ComicBalloon(kind="speech", text="short", reading_order=4),
                    ],
                    sfx=[],
                )
            ],
        )

        warnings = lint_comic_script(k2, k3)

        assert any("10 panels" in w and "limit 9" in w for w in warnings)
        assert any("4 balloons" in w and "limit 3" in w for w in warnings)
        assert any("19 words" in w and "limit 18" in w for w in warnings)
        assert len(warnings) == 3

    def test_clean_script_produces_no_warnings(self):
        # The canonical fixtures respect every limit.
        assert lint_comic_script(_k2(), _k3()) == []


class TestComicImageConcurrency:
    """The images step fans pages out when config.concurrency > 1, preserving
    resume/skip-existing semantics and the failure sink."""

    def test_concurrency_generates_all_pages(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        # Full pipeline with a 3-page comic and --concurrency 3: every page is
        # rendered, and the resolved concurrency is captured in the manifest.
        _register_text_pages(mock_client, n_pages=3)
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )

        with patch.object(
            pipeline, "_make_image_client", return_value=MockImageClient()
        ):
            pipeline.run_comic_pipeline(
                ComicRunConfig(
                    provider="gemini",
                    skip_refs=True,
                    skip_images=False,
                    concurrency=3,
                )
            )

        images = sorted((pipeline.output_dir / "images").glob("page-*"))
        assert [p.stem for p in images] == ["page-001", "page-002", "page-003"]

        manifest = yaml.safe_load((pipeline.output_dir / "manifest.yaml").read_text())
        assert manifest["concurrency"] == 3

    def test_concurrent_skips_existing_pages(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        # skip-existing still holds at concurrency > 1: a page whose image is
        # already on disk is not re-rendered when force is False.
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )
        page_prompts = [_page_prompt(n) for n in (1, 2, 3)]

        # Pre-write page 2's image so it should be skipped.
        images_dir = pipeline.output_dir / "images"
        images_dir.mkdir(parents=True, exist_ok=True)
        existing = images_dir / "page-002.png"
        existing.write_bytes(b"fake-png")

        image_client = MockImageClient()
        with patch.object(pipeline, "_make_image_client", return_value=image_client):
            pipeline._run_comic_images(
                page_prompts,
                ComicRunConfig(concurrency=3),
                image_model=None,
            )

        # Only pages 1 and 3 were generated; page 2 was skipped and preserved.
        assert image_client._call_count == 2
        assert existing.read_bytes() == b"fake-png"
        rendered = sorted(p.stem for p in images_dir.glob("page-*"))
        assert rendered == ["page-001", "page-002", "page-003"]

    def test_concurrent_failure_lands_in_sink_without_killing_run(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        # A page that fails to render at concurrency > 1 is recorded in the
        # failure sink and does not abort the other pages.
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )
        page_prompts = [
            _page_prompt(1),
            _page_prompt(2, extra=" FAILHERE"),
            _page_prompt(3),
        ]

        image_client = _FailOnMarkerImageClient("FAILHERE")
        with patch.object(pipeline, "_make_image_client", return_value=image_client):
            pipeline._run_comic_images(
                page_prompts,
                ComicRunConfig(concurrency=3),
                image_model=None,
            )

        # The failing page landed in the run-level sink (page index 2)...
        assert len(pipeline.image_failures) == 1
        assert pipeline.image_failures[0].index == 2
        # ...and the other two pages rendered despite it.
        rendered = sorted(
            p.stem for p in (pipeline.output_dir / "images").glob("page-*")
        )
        assert rendered == ["page-001", "page-003"]


class TestValidatorRegistration:
    def test_comic_is_wired_in_pipeline_config(self):
        from polyptych.pipeline import (
            COMIC_MODELS,
            COMIC_OUTPUT_FILES as OUT,
            COMIC_STEPS,
        )

        assert COMIC_STEPS == [
            "a0",
            "k0",
            "refs",
            "k1",
            "k2",
            "k3",
            "kc",
            "prompts",
            "images",
            "edit",
        ]
        assert COMIC_MODELS["k1"].__name__ == "TaskK1Output"
        assert COMIC_MODELS["k3"].__name__ == "TaskK3Output"
        assert COMIC_MODELS["kc"].__name__ == "TaskKcCritique"
        assert "k2" in OUT
        assert OUT["kc"] == "task-kc-critique.yaml"


def _run_with_refs(pipeline, image_client, **config) -> None:
    with patch.object(pipeline, "_make_image_client", return_value=image_client):
        pipeline.run_comic_pipeline(
            ComicRunConfig(provider="gemini", skip_critique=True, **config)
        )


class _FailingSheetClient(MockImageClient):
    """Fails for the character sheet, renders everything else."""

    def generate_image(self, prompt, output_dir: Path, **kwargs) -> Path:
        if "CHARACTER REFERENCE SHEET" in prompt.full_prompt:
            raise RuntimeError("boom")
        return super().generate_image(prompt, output_dir, **kwargs)


class TestReferenceSheets:
    """The sheets, and what a later run does with them."""

    def _pipeline(self, tmp_path, source_text, config, mock_client):
        _register_text(mock_client)
        return _build_pipeline(tmp_path, source_text, config, mock_client)

    def test_page_prompt_lists_the_sheets_it_attaches(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        pipeline = self._pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )
        _run_with_refs(pipeline, MockImageClient(), to_step="prompts")

        data = yaml.safe_load(
            (pipeline.output_dir / "prompts" / "page-001-prompt.yaml").read_text()
        )
        assert [Path(p).stem for p in data["reference_images"]] == [
            "ref-alice",
            "ref-office",
        ]
        assert "Image 1: character sheet of Alice" in data["full_prompt"]
        assert "Image 2: view of the location Office" in data["full_prompt"]

    def test_sheets_are_found_after_the_output_dir_moved(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        pipeline = self._pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )
        _run_with_refs(pipeline, MockImageClient(), to_step="prompts")
        moved = tmp_path / "moved"
        pipeline.output_dir.rename(moved)
        pipeline.output_dir = moved
        _run_with_refs(
            pipeline, MockImageClient(), from_step="prompts", to_step="prompts"
        )

        data = yaml.safe_load((moved / "prompts" / "page-001-prompt.yaml").read_text())
        assert data["reference_images"] == [
            str(moved / "references" / "ref-alice.png"),
            str(moved / "references" / "ref-office.png"),
        ]

    def test_prop_gets_a_sheet_and_reaches_its_pages(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        locket = Prop(
            name="the locket",
            appearance="oval, silver, cracked lid",
            first_paragraph=1,
            description="Holds the clue.",
        )
        k3 = _k3()
        k3.panels[0].props = ["the locket"]
        mock_client.register_structured("a0", make_a0_output(props=[locket]))
        mock_client.register_structured("k0", _k0())
        mock_client.register_structured("k1", _k1())
        mock_client.register_structured("k2", _k2())
        mock_client.register_structured("k3", k3)
        pipeline = _build_pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )
        _run_with_refs(pipeline, MockImageClient(), to_step="prompts")

        data = yaml.safe_load(
            (pipeline.output_dir / "prompts" / "page-001-prompt.yaml").read_text()
        )
        assert [Path(p).stem for p in data["reference_images"]] == [
            "ref-alice",
            "ref-the_locket",
            "ref-office",
        ]
        assert "the locket: oval, silver, cracked lid" in data["full_prompt"]
        # K3 has to know the default look it may deviate from.
        k3_prompt = mock_client.last_call("k3")["prompt"]
        assert "Alice (protagonist): grey coat" in k3_prompt
        assert "Office: night; overhead lamp" in k3_prompt

    def test_run_level_references_join_the_sheets(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        # The image client applies its default references only to calls without
        # references of their own, so --ref-image has to be listed per page.
        style = tmp_path / "brand.png"
        style.write_bytes(b"png")
        pipeline = self._pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )
        _run_with_refs(
            pipeline, MockImageClient(), to_step="prompts", ref_images=[str(style)]
        )

        data = yaml.safe_load(
            (pipeline.output_dir / "prompts" / "page-001-prompt.yaml").read_text()
        )
        assert data["reference_images"][-1] == str(style)
        assert "Image 3: general style reference" in data["full_prompt"]

    def test_provider_without_references_gets_no_sheets(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        pipeline = self._pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )
        with patch("polyptych.pipeline_comic._supports_references", return_value=False):
            _run_with_refs(pipeline, MockImageClient(), to_step="prompts")

        assert not (pipeline.output_dir / COMIC_OUTPUT_FILES["refs"]).exists()
        prompt = (pipeline.output_dir / "prompts" / "page-001-prompt.yaml").read_text()
        assert "REFERENCE IMAGES" not in prompt

    def test_failed_sheet_holds_back_the_pages_and_is_retried(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        pipeline = self._pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )
        _run_with_refs(pipeline, _FailingSheetClient())

        assert len(pipeline.image_failures) == 1
        assert list((pipeline.output_dir / "images").glob("page-*")) == []

        # The next run starts past refs, and still repairs the failed sheet.
        again = _build_pipeline(tmp_path, source_text, comic_model_config, mock_client)
        client = MockImageClient()
        _run_with_refs(again, client, from_step="prompts")

        refs = yaml.safe_load(
            (again.output_dir / COMIC_OUTPUT_FILES["refs"]).read_text()
        )
        assert refs["total_failed"] == 0
        assert {r["subject_name"] for r in refs["references"]} == {"Alice", "Office"}
        assert client._call_count == 2  # one sheet, one page
        assert len(list((again.output_dir / "images").glob("page-*"))) == 1

    def test_naming_a_subject_redraws_only_that_sheet(
        self, tmp_path, source_text, comic_model_config, mock_client
    ):
        pipeline = self._pipeline(
            tmp_path, source_text, comic_model_config, mock_client
        )
        _run_with_refs(pipeline, MockImageClient(), to_step="refs")

        again = _build_pipeline(tmp_path, source_text, comic_model_config, mock_client)
        client = MockImageClient()
        _run_with_refs(
            again, client, from_step="refs", to_step="refs", ref_locations=["office"]
        )

        assert client._call_count == 1
        names = {p.name for p in (again.output_dir / "references").iterdir()}
        # The replaced sheet is kept.
        assert {"ref-office.png", "ref-office.v1.png", "ref-alice.png"} <= names
        refs = yaml.safe_load(
            (again.output_dir / COMIC_OUTPUT_FILES["refs"]).read_text()
        )
        assert len(refs["references"]) == 2


class TestCrossValidation:
    def _findings(self, **overrides) -> dict[str, str]:
        outputs = {
            "a0": make_a0_output(),
            "k0": _k0(),
            "k1": _k1(),
            "k2": _k2(),
            "k3": _k3(),
        }
        outputs.update(overrides)
        return {f.check: f.severity for f in comic_findings(**outputs)}

    def test_consistent_script_has_no_errors(self):
        assert "error" not in self._findings().values()

    def test_missing_and_unplanned_panels_are_errors(self):
        k3 = _k3()
        k3.panels[1].panel_number = 7
        found = self._findings(k3=k3)
        assert found["panel_without_script"] == "error"
        assert found["unplanned_panel"] == "error"

    def test_unknown_beat_is_an_error_and_uncovered_beat_a_warning(self):
        k2 = _k2()
        k2.pages[0].panels[1].beat_ref = 9
        found = self._findings(k2=k2)
        assert found["unknown_beat"] == "error"
        assert found["beat_without_panel"] == "warning"


class TestPagePromptState:
    def test_clothing_is_a_default_the_panel_can_override(self):
        cast = {c.name: c for c in make_a0_output().characters}
        brief = _character_brief("Alice", cast)
        assert "dark brown hair" in brief
        assert (
            "Default clothing, unless a panel's ART says otherwise: grey coat" in brief
        )
        assert _character_brief("Nobody", cast) == "Nobody"


@pytest.mark.parametrize(
    ("style", "banned"),
    [
        ("Painterly gothic interiors, thatched roofs, engraved lettering.", True),
        ("Coarse Ben-Day / halftone dots in every flat color.", False),
        ("Shadows built from cross-hatching.", False),
        ("Oil paint with visible canvas tooth.", False),
    ],
)
def test_surface_pattern_ban_spares_styles_drawn_in_a_texture(style, banned):
    assert bool(_surface_rules([style])) is banned
