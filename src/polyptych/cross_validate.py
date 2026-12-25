"""Cross-task referential integrity checks for ``polyptych validate``.

Schema validation checks each task YAML in isolation; the errors that actually
occur in practice — especially in local-skill mode where an agent writes the
YAML — span tasks: dangling scene-beat references, slide-count mismatches
between task3/task4/task6/task7, paragraph citations beyond the source's
length. This module adds a per-pipeline cross-task pass that runs after schema
validation whenever at least two task files are present.

Hard referential breaks are ``error`` (non-zero exit); soft content rules
(headline/quote word limits) are ``warning``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal

import yaml
from pydantic import BaseModel

from .models import (
    Task2Output,
    Task3Output,
    Task4Output,
    Task6Output,
    Task7Output,
    TaskA0Output,
    TaskK0Output,
    TaskK1Output,
    TaskK2Output,
    TaskK3Output,
)
from .pipeline_config import COMIC_MODELS, COMIC_OUTPUT_FILES, TASK_OUTPUT_FILES
from .text_utils import parse_paragraphs

# Soft content rules, from the task prompts: headlines max 8 words (task-04
# and task-06, aligned in TASK-86), quotes and callouts max 25 words (task-04
# and task-06).
HEADLINE_MAX_WORDS = 8
QUOTE_MAX_WORDS = 25
CALLOUT_MAX_WORDS = 25


@dataclass
class Finding:
    """A single cross-task validation finding."""

    severity: Literal["error", "warning"]
    check: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {
            "severity": self.severity,
            "check": self.check,
            "message": self.message,
        }


def _load_valid(
    output_dir: Path,
    task_name: str,
    model: type[BaseModel],
    output_files: dict[str, str] = TASK_OUTPUT_FILES,
) -> BaseModel | None:
    """Load a task output if its file exists and passes schema validation.

    Schema failures are reported by the per-task validation pass; cross-task
    checks simply skip files they cannot parse.
    """
    path = output_dir / output_files[task_name]
    if not path.exists():
        return None
    try:
        data = yaml.safe_load(path.read_text())
        if data is None:
            return None
        return model.model_validate(data)
    except Exception:  # noqa: BLE001 - schema pass owns the error report
        return None


def _check_paragraph_refs(
    refs: list[tuple[str, int]],
    max_paragraph: int,
    file_label: str,
    findings: list[Finding],
) -> None:
    """Flag paragraph references outside [1, max_paragraph]."""
    for location, value in refs:
        if value < 1 or value > max_paragraph:
            findings.append(
                Finding(
                    "error",
                    "paragraph_out_of_range",
                    f"{file_label}: {location} references paragraph {value}, "
                    f"but source.md has {max_paragraph} paragraphs",
                )
            )


def cross_validate_slide(output_dir: Path) -> list[Finding]:
    """Cross-task checks for the slide pipeline (task1–task7)."""
    findings: list[Finding] = []

    task2 = _load_valid(output_dir, "task2", Task2Output)
    task3 = _load_valid(output_dir, "task3", Task3Output)
    task4 = _load_valid(output_dir, "task4", Task4Output)
    task6 = _load_valid(output_dir, "task6", Task6Output)
    task7 = _load_valid(output_dir, "task7", Task7Output)

    f2 = TASK_OUTPUT_FILES["task2"]
    f3 = TASK_OUTPUT_FILES["task3"]
    f4 = TASK_OUTPUT_FILES["task4"]

    # ── 1. Dangling scene_beat_id: task4 → task2 ────────────────────────────
    if task2 is not None and task4 is not None:
        assert isinstance(task2, Task2Output) and isinstance(task4, Task4Output)
        beat_ids = {beat.beat_id for beat in (task2.scene_beats or [])}
        for alloc in task4.allocations:
            if alloc.scene_beat_id and alloc.scene_beat_id not in beat_ids:
                known = ", ".join(sorted(beat_ids)) if beat_ids else "none"
                findings.append(
                    Finding(
                        "error",
                        "dangling_scene_beat_id",
                        f"{f4}: slide {alloc.slide_number} references "
                        f"scene_beat_id '{alloc.scene_beat_id}' which does not "
                        f"exist in {f2} (known beat_ids: {known})",
                    )
                )

    # ── 2. Slide-number consistency across task3/task4/task6/task7 ──────────
    slide_sets: dict[str, set[int]] = {}
    if task3 is not None:
        assert isinstance(task3, Task3Output)
        slide_sets[f"{f3} slide_sequence"] = {
            item.slide_number for item in task3.slide_sequence
        }
        if task3.slide_count != len(task3.slide_sequence):
            findings.append(
                Finding(
                    "error",
                    "slide_count_mismatch",
                    f"{f3}: slide_count is {task3.slide_count} but "
                    f"slide_sequence has {len(task3.slide_sequence)} entries",
                )
            )
    if task4 is not None:
        assert isinstance(task4, Task4Output)
        slide_sets[f"{f4} allocations"] = {
            alloc.slide_number for alloc in task4.allocations
        }
    if task6 is not None:
        assert isinstance(task6, Task6Output)
        slide_sets[f"{TASK_OUTPUT_FILES['task6']} slides"] = {
            slide.number for slide in task6.slides
        }
    if task7 is not None:
        assert isinstance(task7, Task7Output)
        slide_sets[f"{TASK_OUTPUT_FILES['task7']} slide_prompts"] = {
            prompt.slide_number for prompt in task7.slide_prompts
        }

    if len(slide_sets) >= 2:
        labels = list(slide_sets)
        reference_label = labels[0]
        reference = slide_sets[reference_label]
        for label in labels[1:]:
            if slide_sets[label] != reference:
                missing = sorted(reference - slide_sets[label])
                extra = sorted(slide_sets[label] - reference)
                detail = []
                if missing:
                    detail.append(f"missing slides {missing}")
                if extra:
                    detail.append(f"unexpected slides {extra}")
                findings.append(
                    Finding(
                        "error",
                        "slide_set_mismatch",
                        f"{label} does not match {reference_label}: "
                        + "; ".join(detail),
                    )
                )

    # ── 3. Paragraph references vs the actual source ────────────────────────
    source_path = output_dir / "source.md"
    if source_path.exists():
        max_paragraph = len(parse_paragraphs(source_path.read_text()))
        if max_paragraph > 0:
            if task2 is not None:
                assert isinstance(task2, Task2Output)
                refs: list[tuple[str, int]] = []
                for section in task2.structural_analysis.sections:
                    # Contiguous range — checking the endpoints covers it.
                    refs.append(
                        (
                            f"section '{section.id}' paragraph_start",
                            section.paragraph_start,
                        )
                    )
                    refs.append(
                        (f"section '{section.id}' paragraph_end", section.paragraph_end)
                    )
                refs.extend(
                    (f"quotable_passage '{q.id}' source_paragraph", q.source_paragraph)
                    for q in task2.quotable_passages
                )
                for beat in task2.scene_beats or []:
                    refs.extend(
                        (f"scene_beat '{beat.beat_id}' source_paragraphs", p)
                        for p in beat.source_paragraphs
                    )
                _check_paragraph_refs(refs, max_paragraph, f2, findings)
            if task4 is not None:
                assert isinstance(task4, Task4Output)
                refs = []
                for alloc in task4.allocations:
                    label = f"slide {alloc.slide_number}"
                    if alloc.headline.source_paragraph is not None:
                        refs.append(
                            (f"{label} headline", alloc.headline.source_paragraph)
                        )
                    if (
                        alloc.subheadline is not None
                        and alloc.subheadline.source_paragraph is not None
                    ):
                        refs.append(
                            (f"{label} subheadline", alloc.subheadline.source_paragraph)
                        )
                    if (
                        alloc.quote is not None
                        and alloc.quote.source_paragraph is not None
                    ):
                        refs.append((f"{label} quote", alloc.quote.source_paragraph))
                    if (
                        alloc.callout is not None
                        and alloc.callout.source_paragraph is not None
                    ):
                        refs.append(
                            (f"{label} callout", alloc.callout.source_paragraph)
                        )
                    refs.extend(
                        (f"{label} body_text", p)
                        for p in alloc.body_text.source_paragraphs
                    )
                _check_paragraph_refs(refs, max_paragraph, f4, findings)

    # ── 4. task3 source_section → task2 sections ────────────────────────────
    if task2 is not None and task3 is not None:
        assert isinstance(task2, Task2Output) and isinstance(task3, Task3Output)
        known_sections: set[str] = set()
        for section in task2.structural_analysis.sections:
            known_sections.add(section.id)
            if section.title:
                known_sections.add(section.title)
        for item in task3.slide_sequence:
            if item.source_section not in known_sections:
                findings.append(
                    Finding(
                        "error",
                        "unknown_source_section",
                        f"{f3}: slide {item.slide_number} references "
                        f"source_section '{item.source_section}' which matches "
                        f"no section id or title in {f2} "
                        f"(known: {', '.join(sorted(known_sections))})",
                    )
                )

    # ── 5. Arc peaks/nadir/concession → existing slide numbers ──────────────
    if task3 is not None:
        assert isinstance(task3, Task3Output)
        numbers = {item.slide_number for item in task3.slide_sequence}
        arc = task3.arc_visualization
        arc_refs = [("peaks", p) for p in arc.peaks]
        if arc.nadir is not None:
            arc_refs.append(("nadir", arc.nadir))
        if arc.concession is not None:
            arc_refs.append(("concession", arc.concession))
        for field, slide_number in arc_refs:
            if slide_number not in numbers:
                findings.append(
                    Finding(
                        "error",
                        "arc_slide_missing",
                        f"{f3}: arc_visualization.{field} references slide "
                        f"{slide_number}, which is not in slide_sequence",
                    )
                )

    # ── 6. Soft content rules (warnings) ────────────────────────────────────
    if task6 is not None:
        assert isinstance(task6, Task6Output)
        f6 = TASK_OUTPUT_FILES["task6"]
        for slide in task6.slides:
            headline = slide.content.headline
            if headline and len(headline.split()) > HEADLINE_MAX_WORDS:
                findings.append(
                    Finding(
                        "warning",
                        "headline_too_long",
                        f"{f6}: slide {slide.number} headline has "
                        f"{len(headline.split())} words "
                        f"(limit {HEADLINE_MAX_WORDS}): {headline!r}",
                    )
                )
            quote = slide.content.quote
            if quote and len(quote.split()) > QUOTE_MAX_WORDS:
                findings.append(
                    Finding(
                        "warning",
                        "quote_too_long",
                        f"{f6}: slide {slide.number} quote has "
                        f"{len(quote.split())} words (limit {QUOTE_MAX_WORDS})",
                    )
                )
            callout = slide.content.callout
            if callout and len(callout.split()) > CALLOUT_MAX_WORDS:
                findings.append(
                    Finding(
                        "warning",
                        "callout_too_long",
                        f"{f6}: slide {slide.number} callout has "
                        f"{len(callout.split())} words (limit {CALLOUT_MAX_WORDS})",
                    )
                )

    return findings


# Lettering and layout limits, from the k2 and k3 task prompts.
MAX_BALLOON_WORDS = 18
MAX_BALLOONS_PER_PANEL = 3
MAX_PANELS_PER_PAGE = 9


def lint_comic_script(k2_output: TaskK2Output, k3_output: TaskK3Output) -> list[str]:
    """Pages and panels that exceed the limits the k2 and k3 prompts set."""
    warnings: list[str] = []
    for page in k2_output.pages:
        if len(page.panels) > MAX_PANELS_PER_PAGE:
            warnings.append(
                f"page {page.page_number} has {len(page.panels)} panels "
                f"(limit {MAX_PANELS_PER_PAGE})"
            )
    for panel in k3_output.panels:
        where = f"page {panel.page_number} panel {panel.panel_number}"
        if len(panel.balloons) > MAX_BALLOONS_PER_PANEL:
            warnings.append(
                f"{where} has {len(panel.balloons)} balloons "
                f"(limit {MAX_BALLOONS_PER_PANEL})"
            )
        for balloon in panel.balloons:
            words = len(balloon.text.split())
            if words > MAX_BALLOON_WORDS:
                warnings.append(
                    f"{where} balloon {balloon.reading_order} has {words} words "
                    f"(limit {MAX_BALLOON_WORDS})"
                )
    return warnings


def comic_findings(
    *,
    a0: TaskA0Output | None = None,
    k0: TaskK0Output | None = None,
    k1: TaskK1Output | None = None,
    k2: TaskK2Output | None = None,
    k3: TaskK3Output | None = None,
    max_paragraph: int | None = None,
) -> list[Finding]:
    """Check the comic's task outputs against each other.

    Broken references are errors. Names that A0 does not know are warnings: the
    page still renders, but without a reference sheet for that subject.
    """
    findings: list[Finding] = []

    def error(check: str, message: str) -> None:
        findings.append(Finding("error", check, message))

    def warn(check: str, message: str) -> None:
        findings.append(Finding("warning", check, message))

    if k1 is not None:
        file = COMIC_OUTPUT_FILES["k1"]
        numbers = [b.beat_number for b in k1.beats]
        if numbers != list(range(1, len(numbers) + 1)):
            error(
                "beat_numbering", f"{file}: beats are not numbered 1 to {len(numbers)}"
            )
        if k1.total_beats != len(numbers):
            error(
                "beat_count",
                f"{file}: total_beats is {k1.total_beats}, but {len(numbers)} are listed",
            )
        if max_paragraph is not None:
            _check_paragraph_refs(
                [
                    (f"beat {b.beat_number}", ref)
                    for b in k1.beats
                    for ref in b.paragraph_refs
                ],
                max_paragraph,
                file,
                findings,
            )
        if k0 is not None:
            for beat in k1.beats:
                if beat.sequence_ref > len(k0.key_sequences):
                    error(
                        "unknown_sequence",
                        f"{file}: beat {beat.beat_number} has sequence_ref "
                        f"{beat.sequence_ref}, but k0 lists "
                        f"{len(k0.key_sequences)} sequences",
                    )
            covered = {b.sequence_ref for b in k1.beats}
            for i, sequence in enumerate(k0.key_sequences, start=1):
                if i not in covered:
                    warn(
                        "sequence_without_beat",
                        f"{file}: no beat covers sequence {i} ({sequence.sequence})",
                    )

    if k2 is not None:
        file = COMIC_OUTPUT_FILES["k2"]
        for page in k2.pages:
            if page.panel_count != len(page.panels):
                error(
                    "panel_count",
                    f"{file}: page {page.page_number} has panel_count "
                    f"{page.panel_count}, but {len(page.panels)} panels are listed",
                )
        if k1 is not None:
            beats = {b.beat_number for b in k1.beats}
            used = {panel.beat_ref for page in k2.pages for panel in page.panels}
            for ref in sorted(used - beats):
                error("unknown_beat", f"{file}: beat_ref {ref} does not exist in k1")
            for ref in sorted(beats - used):
                warn("beat_without_panel", f"{file}: no panel shows beat {ref}")

    if k2 is not None and k3 is not None:
        file = COMIC_OUTPUT_FILES["k3"]
        planned = {
            (page.page_number, panel.panel_number): panel.beat_ref
            for page in k2.pages
            for panel in page.panels
        }
        scripted = {(p.page_number, p.panel_number): p.beat_ref for p in k3.panels}
        for page_no, panel_no in sorted(planned.keys() - scripted.keys()):
            error(
                "panel_without_script",
                f"{file}: page {page_no} panel {panel_no} is planned in k2 but has "
                "no script",
            )
        for page_no, panel_no in sorted(scripted.keys() - planned.keys()):
            error(
                "unplanned_panel",
                f"{file}: page {page_no} panel {panel_no} is not planned in k2 and "
                "will not be drawn",
            )
        for key in sorted(planned.keys() & scripted.keys()):
            if planned[key] != scripted[key]:
                warn(
                    "beat_mismatch",
                    f"{file}: page {key[0]} panel {key[1]} shows beat "
                    f"{scripted[key]}, but k2 plans beat {planned[key]}",
                )
        for message in lint_comic_script(k2, k3):
            warn("script_limits", f"{file}: {message}")

    if a0 is not None and k3 is not None:
        file = COMIC_OUTPUT_FILES["k3"]
        unknown: dict[tuple[str, str], list[str]] = {}
        cast = {c.name for c in a0.characters}
        places = {loc.name for loc in a0.locations}
        props = {p.name for p in a0.props}
        for panel in k3.panels:
            where = f"{panel.page_number}.{panel.panel_number}"
            for name in panel.characters:
                if name not in cast:
                    unknown.setdefault(("character", name), []).append(where)
            for name in panel.props:
                if name not in props:
                    unknown.setdefault(("prop", name), []).append(where)
            if panel.location and panel.location not in places:
                unknown.setdefault(("location", panel.location), []).append(where)
        for (kind, name), panels in unknown.items():
            warn(
                f"unknown_{kind}",
                f"{file}: {kind} {name!r} is not in a0, so its panels get no "
                f"reference sheet (page.panel: {', '.join(panels)})",
            )

    return findings


def cross_validate_comic(output_dir: Path) -> list[Finding]:
    """Cross-task checks for the comic pipeline (a0, k0 to k3)."""
    outputs: dict[str, Any] = {
        task: _load_valid(output_dir, task, COMIC_MODELS[task], COMIC_OUTPUT_FILES)
        for task in ("a0", "k0", "k1", "k2", "k3")
    }
    source = output_dir / "source.md"
    max_paragraph = (
        max(parse_paragraphs(source.read_text()), default=0)
        if source.exists()
        else None
    )
    return comic_findings(**outputs, max_paragraph=max_paragraph)


# Per-pipeline cross-task validators.
CROSS_VALIDATORS: dict[str, Callable[[Path], list[Finding]]] = {
    "slide": cross_validate_slide,
    "comic": cross_validate_comic,
}


def cross_validate(pipeline: str, output_dir: Path) -> list[Finding]:
    """Run the cross-task checks registered for ``pipeline`` (if any)."""
    validator = CROSS_VALIDATORS.get(pipeline)
    if validator is None:
        return []
    return validator(output_dir)
