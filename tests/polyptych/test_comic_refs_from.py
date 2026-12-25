"""End-to-end tests for the comic pipeline's --refs-from reuse.

The run seeds A0 with the prior run's names, gives the subjects it recognizes the
appearance they had there, and copies the prior sheets.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import yaml

from polyptych.model_config import ModelConfig
from polyptych.models import ReferenceImage, TaskRefsOutput
from polyptych.pipeline import COMIC_OUTPUT_FILES, SlidePipeline
from polyptych.run_config import ComicRunConfig

from .comic_factories import (
    make_a0_output,
    make_appearance,
    make_character,
    make_location,
)
from .mock_client import MockImageClient, MockTextClient


def _build_prior_comic_run(prior_dir: Path) -> None:
    """A completed comic run: Alice + Office, with one imported reference sheet.

    Alice carries a distinctive appearance ("silver chignon") so the lock onto
    the reused sheet is identifiable.
    """
    prior_dir.mkdir(parents=True, exist_ok=True)
    (prior_dir / "references").mkdir(exist_ok=True)
    img = prior_dir / "references" / "ref-alice.png"
    img.write_bytes(b"\x89PNG\r\n")  # content is irrelevant; only the copy matters

    prior_a0 = make_a0_output(
        characters=[
            make_character(
                name="Alice",
                entity_id="CH01",
                appearance=make_appearance(hair="silver chignon"),
            ),
        ],
        locations=[make_location(name="Office", entity_id="LOC01")],
    )
    (prior_dir / COMIC_OUTPUT_FILES["a0"]).write_text(
        yaml.safe_dump(prior_a0.model_dump())
    )
    refs = TaskRefsOutput(
        references=[
            ReferenceImage(
                subject_name="Alice",
                subject_type="character",
                image_path=str(img),
            )
        ],
        total_requested=1,
        total_generated=1,
    )
    (prior_dir / "task-refs-references.yaml").write_text(
        yaml.safe_dump(refs.model_dump())
    )


def _build_pipeline(
    tmp_path: Path, source_text: str, mc: ModelConfig, mock_client: MockTextClient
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


def _read_yaml(path: Path):
    return yaml.safe_load(path.read_text())


class TestComicRefsFrom:
    def test_recurring_locked_refs_copied_and_a0_seeded(
        self,
        tmp_path: Path,
        source_text: str,
        test_model_config: ModelConfig,
        mock_client: MockTextClient,
    ):
        prior = tmp_path / "prior"
        _build_prior_comic_run(prior)

        # This run's fresh A0 (different source): Alice recurs with a wrongly
        # inferred "black bob"; Carol is brand new. The lock must overwrite
        # Alice's hair with the imported "silver chignon" and leave Carol alone.
        this_a0 = make_a0_output(
            characters=[
                make_character(
                    name="Alice", appearance=make_appearance(hair="black bob")
                ),
                make_character(name="Carol", role="supporting"),
            ],
            locations=[make_location(name="Office")],
        )
        mock_client.register_structured("a0", this_a0)

        pipeline = _build_pipeline(
            tmp_path, source_text, test_model_config, mock_client
        )
        pipeline.run_comic_pipeline(
            ComicRunConfig(
                provider="gemini",
                from_step="a0",
                to_step="refs",
                skip_images=True,
                target_beats=2,  # skip K0 estimation; keeps the run to a0 + refs
                refs_from=str(prior),
                skip_refs=True,
            )
        )

        out = pipeline.output_dir

        # 1. Appearance lock is name-scoped: Alice locked to the imported sheet,
        #    new Carol untouched (still the factory default).
        a0_saved = _read_yaml(out / COMIC_OUTPUT_FILES["a0"])
        by_name = {c["name"]: c for c in a0_saved["characters"]}
        assert by_name["Alice"]["appearance"]["hair"] == "silver chignon"
        assert by_name["Carol"]["appearance"]["hair"] == "dark brown hair"

        # 2. Reference sheets copied in → the run is self-contained.
        copied = out / "references" / "ref-alice.png"
        assert copied.is_file()
        refs_saved = _read_yaml(out / "task-refs-references.yaml")
        image_path = Path(refs_saved["references"][0]["image_path"]).resolve()
        assert image_path == copied.resolve()
        assert (out / "references").resolve() in image_path.parents

        # 3. A0 extraction was seeded with the prior run's names (the fix that
        #    makes the name-keyed match land). "Office" is in the cast block but
        #    not coined fresh from the source fixture, so it's discriminating.
        a0_prompt = mock_client.last_call("a0")["prompt"]
        assert "## Known Recurring Cast" in a0_prompt
        assert "- Office" in a0_prompt

    def test_refs_from_draws_only_subjects_without_a_sheet(
        self,
        tmp_path: Path,
        source_text: str,
        test_model_config: ModelConfig,
        mock_client: MockTextClient,
    ):
        """Alice's sheet is copied. The prior run has none for the office."""
        prior = tmp_path / "prior"
        _build_prior_comic_run(prior)

        mock_client.register_structured(
            "a0", make_a0_output(characters=[make_character(name="Alice")])
        )

        pipeline = _build_pipeline(
            tmp_path, source_text, test_model_config, mock_client
        )

        called = {"count": 0}

        def _track(_provider):
            called["count"] += 1
            return MockImageClient()

        with patch.object(pipeline, "_make_image_client", side_effect=_track):
            pipeline.run_comic_pipeline(
                ComicRunConfig(
                    provider="gemini",
                    from_step="a0",
                    to_step="refs",
                    skip_images=True,
                    target_beats=2,
                    refs_from=str(prior),
                )
            )

        assert called["count"] == 1
        refs = _read_yaml(pipeline.output_dir / "task-refs-references.yaml")
        assert {r["subject_name"] for r in refs["references"]} == {"Alice", "Office"}
        assert (pipeline.output_dir / "references" / "ref-alice.png").is_file()
