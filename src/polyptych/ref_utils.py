"""Shared reference-image utilities.

Covers a style preset's companion exemplar image, image generation with
optional references, and the reference sheets a run draws, merges or takes over
from an earlier run.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

from .models import ReferenceImage, TaskA0Output, TaskRefsOutput

if TYPE_CHECKING:
    from pixbridge.client import ImageClient
    from pixbridge.models import ImagePrompt as ImageGenPrompt


CAST_FILENAME = "task-a0-characters.yaml"
REFS_FILENAME = "task-refs-references.yaml"

_STYLE_EXEMPLAR_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")


def find_style_exemplar(style_path: Path | str | None) -> Path | None:
    """Return a sibling exemplar image for a style-preset .md file, if present.

    Convention: a style preset at ``prompts/style-transfer/<cat>/<name>.md`` may
    have a companion exemplar image at ``prompts/style-transfer/<cat>/<name>.{png,jpg,jpeg,webp}``.
    When generating with a provider that supports reference images (gpt-image-2,
    gemini), the exemplar is passed as the first reference to anchor visual
    style. Returns ``None`` if no companion image exists.
    """
    if style_path is None:
        return None
    p = Path(style_path)
    if not p.is_file():
        return None
    for ext in _STYLE_EXEMPLAR_EXTENSIONS:
        candidate = p.with_suffix(ext)
        if candidate.is_file():
            return candidate
    return None


def generate_image_with_optional_refs(
    image_client: "ImageClient",
    prompt: "ImageGenPrompt",
    frame_ref_paths: list[Path],
    output_dir: Path,
    model: str | None = None,
    size: str | None = None,
    aspect_ratio: str = "16:9",
    quality: str | None = None,
) -> Path:
    """Generate an image, using reference images if any are provided.

    Args:
        image_client: Initialized ImageClient.
        prompt: Image generation prompt.
        frame_ref_paths: Reference image paths (empty = no refs).
        output_dir: Directory to write the generated image.
        model: Image generation model name.
        size: Size preset.
        aspect_ratio: Aspect ratio.
        quality: Quality level.

    Returns:
        Path to the generated image.
    """
    if frame_ref_paths:
        return image_client.generate_image_with_references(
            prompt=prompt,
            reference_images=frame_ref_paths,
            output_dir=output_dir,
            model=model,
            size=size,
            aspect_ratio=aspect_ratio,
            quality=quality,
        )
    return image_client.generate_image(
        prompt=prompt,
        output_dir=output_dir,
        model=model,
        size=size,
        aspect_ratio=aspect_ratio,
        quality=quality,
    )


# ---------------------------------------------------------------------------
# Reference sheets of a run
# ---------------------------------------------------------------------------


def merge_refs_manifest(
    prior: TaskRefsOutput | None, fresh: TaskRefsOutput
) -> TaskRefsOutput:
    """Merge a partial sheet run over the manifest saved before it.

    A run limited to some subjects returns only those, and saving it as is would
    detach every other sheet from the pages. Fresh entries replace prior ones for
    the same subject, except that a failed entry never replaces a good one: the
    prior image is still on disk, so the prior entry still describes it.
    """
    if prior is None:
        return fresh

    def key(ref: ReferenceImage) -> tuple[str, str, str | None]:
        return (ref.subject_type, ref.subject_name, ref.state_name)

    merged = {key(ref): ref for ref in prior.references}
    for ref in fresh.references:
        previous = merged.get(key(ref))
        if ref.failed and previous is not None and not previous.failed:
            continue
        merged[key(ref)] = ref
    references = list(merged.values())
    failed = sum(1 for ref in references if ref.failed)
    return TaskRefsOutput(
        references=references,
        total_requested=len(references),
        total_generated=len(references) - failed,
        total_failed=failed,
    )


def missing_subjects(
    cast: TaskA0Output, refs: TaskRefsOutput
) -> dict[str, list[str] | None]:
    """Subjects of ``cast`` that should have a sheet and have none.

    Keyed like the subject filters of the refs step. ``minor`` subjects get no
    sheet; failed ones count as missing.
    """
    drawn = {
        (ref.subject_type, ref.subject_name.lower())
        for ref in refs.references
        if not ref.failed
    }
    return {
        key: [
            s.name
            for s in subjects
            if getattr(s, "role", None) != "minor"
            and (kind, s.name.lower()) not in drawn
        ]
        for key, kind, subjects in (
            ("characters", "character", cast.characters),
            ("locations", "place", cast.locations),
            ("props", "item", cast.props),
        )
    }


def import_external_refs(
    refs_from: Path | str, output_dir: Path | str
) -> TaskRefsOutput:
    """Copy the reference sheets of a prior run into ``output_dir``.

    The images go to ``<output_dir>/references/`` and the returned manifest
    points at the copies, so the prior run can be deleted afterwards. Entries
    whose image cannot be found are dropped.

    Raises:
        FileNotFoundError: If ``refs_from`` has no reference-sheet manifest.
    """
    refs_dir = Path(refs_from)
    manifest = refs_dir / REFS_FILENAME
    if not manifest.exists():
        raise FileNotFoundError(f"--refs-from: no {REFS_FILENAME} found in {refs_dir}")
    prior = TaskRefsOutput.model_validate(yaml.safe_load(manifest.read_text()))
    dest_dir = Path(output_dir) / "references"
    dest_dir.mkdir(parents=True, exist_ok=True)

    references: list[ReferenceImage] = []
    for ref in prior.references:
        if ref.failed or not ref.image_path:
            continue
        candidates = [
            refs_dir / "references" / Path(ref.image_path).name,
            Path(ref.image_path),
        ]
        src = next((c for c in candidates if c.exists()), None)
        if src is None:
            print(f"[refs] WARNING: sheet for {ref.subject_name} not found, skipped")
            continue
        dest = dest_dir / src.name
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        references.append(ref.model_copy(update={"image_path": str(dest)}))
    return TaskRefsOutput(
        references=references,
        total_requested=len(references),
        total_generated=len(references),
    )


def load_prior_cast(refs_from: Path | str) -> TaskA0Output | None:
    """Load the cast a prior run's sheets were drawn from, if it is there."""
    path = Path(refs_from) / CAST_FILENAME
    if not path.exists():
        return None
    return TaskA0Output.model_validate(yaml.safe_load(path.read_text()))


def lock_cast_appearance(cast: TaskA0Output, prior: TaskA0Output) -> list[str]:
    """Give subjects that ``prior`` also has the appearance they had there.

    Changes ``cast`` in place. The page prompts describe each character in
    words next to the attached sheet; without this, those words would describe
    the freshly extracted look and contradict the reused image. Subjects match by
    name. Returns the matched names.
    """
    matched: list[str] = []
    for subjects, prior_subjects in (
        (cast.characters, prior.characters),
        (cast.locations, prior.locations),
        (cast.props, prior.props),
    ):
        looks = {s.name.lower(): s.appearance for s in prior_subjects}
        for subject in subjects:
            look = looks.get(subject.name.lower())
            if look is not None:
                subject.appearance = look  # type: ignore[assignment]
                matched.append(subject.name)
    return matched
