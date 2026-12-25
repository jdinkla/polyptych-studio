"""Tests for the comic KC comprehension critique stage.

Two layers, neither touching a real provider:

- Pure helpers (``_build_comic_reader_view``, ``_needs_refinement``,
  ``_build_coverage_guidance``) are exercised directly.
- The ``run_comic_critique`` loop is driven with ``MockTextClient`` registering
  kc_read / kc_review / kc_refine (and k1/k2/k3 for coverage recovery), covering
  the clarity-refine, skip, clean, and coverage-recovery paths.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from polyptych.model_config import ModelConfig
from polyptych.models import (
    ComicBalloon,
    ComicBeat,
    ComicCritiqueFinding,
    ComicDialogue,
    ComicPage,
    ComicPanel,
    ComicPanelScript,
    ComicReaderItem,
    ComicReaderReport,
    ComicSFX,
    TaskK1Output,
    TaskK2Output,
    TaskK3Output,
    TaskKcCritique,
)
from polyptych.pipeline import COMIC_OUTPUT_FILES, SlidePipeline
from polyptych.pipeline_comic_critique import ComicCritiqueMixin

from .comic_factories import make_a0_output
from .mock_client import MockTextClient

_KC_TASKS = ("a0", "k0", "k1", "k2", "k3", "kc_read", "kc_review", "kc_refine")


# --------------------------------------------------------------------------- #
# Fixtures / factories
# --------------------------------------------------------------------------- #


@pytest.fixture
def kc_model_config() -> ModelConfig:
    return ModelConfig(
        providers={"gemini": {"fast": "test-model", "thinking": "test-model"}},
        tasks={t: "thinking" for t in _KC_TASKS},
        max_output_tokens={t: 16000 for t in _KC_TASKS},
        thinking_budget={},
    )


def _k1(total_beats: int = 2) -> TaskK1Output:
    return TaskK1Output(
        title="The Sealed Room",
        logline="A detective explains the impossible.",
        setting_summary="A country house, one night.",
        total_beats=total_beats,
        beats=[
            ComicBeat(
                beat_number=1,
                summary="The scream behind the locked door.",
                visual_focus="the locked door",
                location="Hall",
                characters=["Alice"],
                dialogue=[ComicDialogue(speaker="Alice", line="Help!")],
            ),
            ComicBeat(
                beat_number=2,
                summary="Alice names the culprit.",
                visual_focus="Alice's sharp eyes",
                location="Hall",
                characters=["Alice"],
            ),
        ],
    )


def _k2() -> TaskK2Output:
    return TaskK2Output(
        total_pages=1,
        pages=[
            ComicPage(
                page_number=1,
                layout="2-tier",
                panel_count=2,
                narrative_function="setup then reveal",
                panels=[
                    ComicPanel(
                        panel_number=1,
                        beat_ref=1,
                        shot_size="establishing",
                        emphasis="large",
                        purpose="establish",
                    ),
                    ComicPanel(
                        panel_number=2,
                        beat_ref=2,
                        shot_size="close_up",
                        emphasis="medium",
                        purpose="reveal",
                    ),
                ],
            )
        ],
    )


def _k3(reveal_text: str = "It was the butler.") -> TaskK3Output:
    return TaskK3Output(
        total_panels=2,
        panels=[
            ComicPanelScript(
                page_number=1,
                panel_number=1,
                beat_ref=1,
                shot_description="Wide shot of a lamp-lit hall, a locked door.",
                characters=["Alice"],
                location="Hall",
                mood="tense",
                balloons=[
                    ComicBalloon(
                        speaker="",
                        kind="caption",
                        text="Midnight.",
                        reading_order=1,
                        placement_hint="top-left",
                    ),
                    ComicBalloon(
                        speaker="Alice",
                        kind="shout",
                        text="Help!",
                        reading_order=2,
                        placement_hint="over-speaker",
                    ),
                ],
                sfx=[ComicSFX(text="BLAM", placement_hint="center")],
            ),
            ComicPanelScript(
                page_number=1,
                panel_number=2,
                beat_ref=2,
                shot_description="Close on Alice's face.",
                characters=["Alice"],
                location="Hall",
                mood="triumphant",
                balloons=[
                    ComicBalloon(
                        speaker="Alice",
                        kind="speech",
                        text=reveal_text,
                        reading_order=1,
                        placement_hint="top",
                    )
                ],
                sfx=[],
            ),
        ],
    )


def _k3_over_budget() -> TaskK3Output:
    """A K3 whose second panel carries 5 balloons — over the ≤3-per-panel cap.

    Reproduces the madame_andermatt blowup: a refine that lands the
    clarity fix but stuffs the panel past the lettering craft budget.
    """
    k3 = _k3()
    k3.panels[1].balloons = [
        ComicBalloon(
            speaker="Alice",
            kind="speech",
            text=f"line {i}",
            reading_order=i,
            placement_hint="",
        )
        for i in range(1, 6)
    ]
    return k3


def _build_pipeline(tmp_path: Path, mc: ModelConfig, mock_client) -> SlidePipeline:
    source_file = tmp_path / "source.md"
    source_file.write_text("Alice solved it. The butler did it.\n")
    pipeline = SlidePipeline(
        source_path=source_file,
        output_dir=tmp_path / "output",
        model_config=mc,
        text_provider="gemini",
        text_fallback=["none"],
    )
    pipeline.text_client = mock_client
    return pipeline


def _finding(verdict: str, severity: str, target: str, **kw) -> ComicCritiqueFinding:
    return ComicCritiqueFinding(
        reader_item=kw.get("reader_item", "why?"),
        verdict=verdict,
        source_evidence=kw.get("source_evidence", "[1]"),
        severity=severity,
        target_step=target,
        suggested_fix=kw.get("suggested_fix", "fix it"),
        page_ref=kw.get("page_ref"),
        panel_ref=kw.get("panel_ref"),
    )


# --------------------------------------------------------------------------- #
# Pure helpers
# --------------------------------------------------------------------------- #


class TestReaderView:
    def test_renders_pages_panels_art_and_lettering(self):
        view = ComicCritiqueMixin._build_comic_reader_view(_k3())
        assert "=== PAGE 1 ===" in view
        assert "[Panel 1]" in view and "[Panel 2]" in view
        assert "ART: Wide shot of a lamp-lit hall" in view
        # caption / shout / speech / sfx rendering variants
        assert '(caption) "Midnight."' in view
        assert 'Alice [shout]: "Help!"' in view
        assert 'Alice: "It was the butler."' in view  # speech: no kind suffix
        assert "SFX: BLAM" in view

    def test_balloons_render_in_reading_order(self):
        view = ComicCritiqueMixin._build_comic_reader_view(_k3())
        assert view.index("Midnight.") < view.index("Help!")  # reading_order 1 < 2

    def test_silent_panel_marked(self):
        k3 = _k3()
        k3.panels[1].balloons = []
        view = ComicCritiqueMixin._build_comic_reader_view(k3)
        assert "LETTERING: (silent panel)" in view

    def test_source_blind_no_a0_briefs(self):
        # The view is built from K3 alone — it cannot leak A0 appearance briefs.
        view = ComicCritiqueMixin._build_comic_reader_view(_k3())
        assert "age_range" not in view and "distinguishing_features" not in view


class TestNeedsRefinement:
    @pytest.mark.parametrize(
        "verdict,severity,expected",
        [
            ("genuinely_missing", "critical", True),
            ("genuinely_missing", "important", True),
            ("present_but_unclear", "important", True),
            ("present_but_unclear", "minor", False),  # minor never triggers
            ("genuinely_missing", "minor", False),
            ("reader_error", "critical", False),  # non-actionable verdict
            ("acceptable_omission", "critical", False),
        ],
    )
    def test_severity_and_verdict_gating(self, verdict, severity, expected):
        from polyptych.tasks.task_kc_critique import _needs_refinement

        crit = TaskKcCritique(
            synopsis="s",
            overall_assessment="a",
            findings=[_finding(verdict, severity, "k1")],
        )
        assert _needs_refinement(crit) is expected


class TestCoverageGuidance:
    def test_substitutes_only_actionable_coverage_gaps(self):
        crit = TaskKcCritique(
            synopsis="s",
            overall_assessment="a",
            findings=[
                _finding(
                    "genuinely_missing", "critical", "k1", suggested_fix="ADD-THE-DUEL"
                ),
                _finding(
                    "genuinely_missing", "minor", "k1", suggested_fix="SKIP-MINOR"
                ),
                _finding(
                    "present_but_unclear",
                    "important",
                    "k3",
                    suggested_fix="CLARITY-NOT-COVERAGE",
                ),
            ],
        )
        block = ComicCritiqueMixin._build_coverage_guidance(crit)
        assert "{coverage_gaps}" not in block  # placeholder substituted
        assert "ADD-THE-DUEL" in block
        assert "SKIP-MINOR" not in block  # minor excluded
        assert "CLARITY-NOT-COVERAGE" not in block  # clarity excluded


# --------------------------------------------------------------------------- #
# run_comic_critique loop (MockTextClient)
# --------------------------------------------------------------------------- #


class TestRunComicCritique:
    def _run(self, tmp_path, mock_client, kc_model_config, **kwargs):
        pipeline = _build_pipeline(tmp_path, kc_model_config, mock_client)
        return pipeline, pipeline.run_comic_critique(
            k1_output=_k1(),
            k2_output=_k2(),
            k3_output=_k3(),
            a0_output=make_a0_output(),
            **kwargs,
        )

    def test_skip_critique_is_a_noop(self, tmp_path, kc_model_config):
        mock = MockTextClient()
        pipeline, (k1, k2, k3, crit) = self._run(
            tmp_path,
            mock,
            kc_model_config,
            skip_critique=True,
        )
        assert crit is None
        assert mock.total_calls() == 0
        assert not (pipeline.output_dir / COMIC_OUTPUT_FILES["kc"]).exists()

    def test_clean_comic_writes_critique_but_no_refine(self, tmp_path, kc_model_config):
        mock = MockTextClient()
        mock.register_structured(
            "kc_read", ComicReaderReport(understood_synopsis="clear", items=[])
        )
        mock.register_structured(
            "kc_review",
            TaskKcCritique(
                synopsis="clear",
                overall_assessment="reads clean",
                findings=[_finding("reader_error", "minor", "none")],
            ),
        )
        pipeline, (k1, k2, k3, crit) = self._run(
            tmp_path,
            mock,
            kc_model_config,
            critique_rounds=2,
        )
        assert crit is not None
        assert mock.call_count("structured:kc_refine") == 0  # no actionable gaps
        assert mock.call_count("structured:kc_read") == 1  # broke after round 1
        # Canonical critique persisted.
        assert (pipeline.output_dir / COMIC_OUTPUT_FILES["kc"]).is_file()

    def test_clarity_refine_only_passes_actionable_findings(
        self, tmp_path, kc_model_config
    ):
        mock = MockTextClient()
        mock.register_structured(
            "kc_read",
            ComicReaderReport(
                understood_synopsis="mostly",
                items=[
                    ComicReaderItem(
                        kind="question", text="who?", page_ref=1, panel_ref=2
                    )
                ],
            ),
        )
        # One actionable clarity gap + one minor clarity gap.
        mock.register_structured(
            "kc_review",
            TaskKcCritique(
                synopsis="mostly",
                overall_assessment="one unclear panel",
                findings=[
                    _finding(
                        "present_but_unclear",
                        "important",
                        "k3",
                        suggested_fix="ADD-NAME-CAPTION",
                        page_ref=1,
                        panel_ref=2,
                    ),
                    _finding(
                        "present_but_unclear",
                        "minor",
                        "k3",
                        suggested_fix="MINOR-TWEAK",
                        page_ref=1,
                        panel_ref=1,
                    ),
                ],
            ),
            repeat=True,
        )
        refined = _k3(reveal_text="It was the butler, Mr. Hand.")
        mock.register_structured("kc_refine", refined, repeat=True)

        pipeline, (k1, k2, k3, crit) = self._run(
            tmp_path,
            mock,
            kc_model_config,
            critique_rounds=1,
        )
        assert mock.call_count("structured:kc_refine") == 1
        # The returned k3 is the refined one, and it was saved as canonical k3.
        assert k3.panels[1].balloons[0].text == "It was the butler, Mr. Hand."
        saved_k3 = yaml.safe_load(
            (pipeline.output_dir / COMIC_OUTPUT_FILES["k3"]).read_text()
        )
        assert saved_k3["panels"][1]["balloons"][0]["text"] == (
            "It was the butler, Mr. Hand."
        )
        # Severity filter: only the important finding reached the refine prompt.
        refine_prompt = mock.last_call("kc_refine")["prompt"]
        assert "ADD-NAME-CAPTION" in refine_prompt
        assert "MINOR-TWEAK" not in refine_prompt

    def test_coverage_recovery_reruns_k1_k2_k3(self, tmp_path, kc_model_config):
        mock = MockTextClient()
        mock.register_structured(
            "kc_read",
            ComicReaderReport(
                understood_synopsis="gap",
                items=[ComicReaderItem(kind="question", text="how did he escape?")],
            ),
            repeat=True,
        )
        mock.register_structured(
            "kc_review",
            TaskKcCritique(
                synopsis="gap",
                overall_assessment="missing the escape beat",
                findings=[
                    _finding(
                        "genuinely_missing",
                        "critical",
                        "k1",
                        suggested_fix="ADD-ESCAPE-BEAT",
                    )
                ],
            ),
            repeat=True,
        )
        # Coverage recovery re-runs k1->k2->k3; register fresh outputs.
        recovered_k1 = _k1(total_beats=3)
        mock.register_structured("k1", recovered_k1, repeat=True)
        mock.register_structured("k2", _k2(), repeat=True)
        mock.register_structured("k3", _k3(), repeat=True)

        pipeline, (k1, k2, k3, crit) = self._run(
            tmp_path,
            mock,
            kc_model_config,
            critique_rounds=1,
            recover_coverage=True,
        )
        # K1/K2/K3 were regenerated exactly once (single round, then loop ends).
        assert mock.call_count("structured:k1") == 1
        assert mock.call_count("structured:k2") == 1
        assert mock.call_count("structured:k3") == 1
        assert k1.total_beats == 3  # the recovered K1
        # Coverage guidance reached the K1 re-run prompt.
        k1_prompt = mock.last_call("k1")["prompt"]
        assert "ADD-ESCAPE-BEAT" in k1_prompt
        # Refine is NOT used on the coverage path.
        assert mock.call_count("structured:kc_refine") == 0

    def test_coverage_gap_without_recovery_is_report_only(
        self, tmp_path, kc_model_config
    ):
        mock = MockTextClient()
        mock.register_structured(
            "kc_read", ComicReaderReport(understood_synopsis="gap", items=[])
        )
        mock.register_structured(
            "kc_review",
            TaskKcCritique(
                synopsis="gap",
                overall_assessment="missing a beat",
                findings=[_finding("genuinely_missing", "critical", "k1")],
            ),
        )
        pipeline, (k1, k2, k3, crit) = self._run(
            tmp_path,
            mock,
            kc_model_config,
            critique_rounds=2,
            recover_coverage=False,
        )
        # No k1 re-run, no refine — the gap is only reported.
        assert mock.call_count("structured:k1") == 0
        assert mock.call_count("structured:kc_refine") == 0
        assert (pipeline.output_dir / COMIC_OUTPUT_FILES["kc"]).is_file()

    def _register_one_clarity_gap(self, mock: MockTextClient) -> None:
        mock.register_structured(
            "kc_read",
            ComicReaderReport(
                understood_synopsis="mostly",
                items=[
                    ComicReaderItem(
                        kind="question", text="who?", page_ref=1, panel_ref=2
                    )
                ],
            ),
        )
        mock.register_structured(
            "kc_review",
            TaskKcCritique(
                synopsis="mostly",
                overall_assessment="one unclear panel",
                findings=[
                    _finding(
                        "present_but_unclear",
                        "important",
                        "k3",
                        suggested_fix="ADD-NAME-CAPTION",
                        page_ref=1,
                        panel_ref=2,
                    )
                ],
            ),
        )

    def test_refine_over_budget_triggers_guided_retry(self, tmp_path, kc_model_config):
        mock = MockTextClient()
        self._register_one_clarity_gap(mock)
        # First refine blows the balloon budget; the guided retry brings it back.
        mock.register_structured("kc_refine", _k3_over_budget())  # attempt 1
        within = _k3(reveal_text="It was the butler, Mr. Hand.")
        mock.register_structured("kc_refine", within)  # guided retry

        pipeline, (k1, k2, k3, crit) = self._run(
            tmp_path, mock, kc_model_config, critique_rounds=1
        )

        # Exactly one retry (two refine calls, no third).
        assert mock.call_count("structured:kc_refine") == 2
        # The retry prompt carried the lint findings.
        retry_prompt = mock.last_call("kc_refine")["prompt"]
        assert "page 1 panel 2 has 5 balloons" in retry_prompt
        assert "limit 3" in retry_prompt
        # Final k3 is the within-budget retry output.
        assert all(len(p.balloons) <= 3 for p in k3.panels)
        assert k3.panels[1].balloons[0].text == "It was the butler, Mr. Hand."
        # The saved critique is stamped with the panels the refine rewrote, so it
        # cannot pose as describing the final script.
        assert crit is not None
        assert crit.refined_panels == ["page 1 panel 2"]
        saved_kc = yaml.safe_load(
            (pipeline.output_dir / COMIC_OUTPUT_FILES["kc"]).read_text()
        )
        assert saved_kc["refined_panels"] == ["page 1 panel 2"]

    def test_refine_still_over_budget_after_retry_warns_not_fails(
        self, tmp_path, kc_model_config, capsys
    ):
        mock = MockTextClient()
        self._register_one_clarity_gap(mock)
        # Both the initial refine and the retry stay over budget.
        mock.register_structured("kc_refine", _k3_over_budget(), repeat=True)

        pipeline, (k1, k2, k3, crit) = self._run(
            tmp_path, mock, kc_model_config, critique_rounds=1
        )

        # Exactly one retry (no infinite loop), and the run did not raise.
        assert mock.call_count("structured:kc_refine") == 2
        # The surviving violation is surfaced as a warning, not a failure.
        out = capsys.readouterr().out
        assert "still over craft budget after retry" in out
        # The (still-imperfect) refined output is kept and the critique is stamped.
        assert any(len(p.balloons) > 3 for p in k3.panels)
        assert crit is not None
        assert crit.refined_panels == ["page 1 panel 2"]
