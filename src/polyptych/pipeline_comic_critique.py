"""Comic comprehension critique-refine loop.

Wraps the finished comic script (K1/K2/K3) with a two-stage *asymmetric*
critique and an optional refine cascade:

- **Stage 1 — blind read**: an independent LLM sees only the comic as a reader
  would (the ordered panel art + lettering, assembled by
  :meth:`_build_comic_reader_view`), *not* the source. Its confusion is the
  signal that something on the page doesn't communicate.
- **Stage 2 — source-grounded review**: a second LLM gets the blind reader's
  report plus the source (and the K0/K1 coverage context) and adjudicates each
  item — coverage gap (→ K1), clarity gap (→ K3), reader error, or acceptable
  omission.

Refinement is routed by finding class:

- **clarity** (``present_but_unclear``) → rewrite only the flagged K3 panels in
  place (tight, low-risk);
- **coverage** (``genuinely_missing``) → re-run K1→K2→K3 with guidance. This is
  structure-changing and gated behind ``recover_coverage`` (default off); the
  critique still *reports* coverage gaps when recovery is disabled.

``skip_critique`` short-circuits to a no-op, returning the inputs unchanged.
"""

from __future__ import annotations

from .cross_validate import lint_comic_script
from .models import (
    ComicCritiqueFinding,
    TaskA0Output,
    TaskK0Output,
    TaskK1Output,
    TaskK2Output,
    TaskK3Output,
    TaskKcCritique,
)
from .pipeline_base import PipelineMixin
from .pipeline_config import COMIC_OUTPUT_FILES, _make_step_logger
from .prompt_loader import load_comic_task_prompt
from .tasks import (
    run_task_k1,
    run_task_k2,
    run_task_k3,
    run_task_kc_read,
    run_task_kc_refine_k3,
    run_task_kc_review,
)
from .tasks.task_kc_critique import _needs_refinement

_ACTIONABLE_SEVERITY = ("critical", "important")


def _balloon_line(speaker: str, kind: str, text: str) -> str:
    """Render one balloon/caption the way a reader would encounter it."""
    if kind == "caption":
        return f'(caption) "{text}"'
    if not speaker:
        return f'({kind}) "{text}"'
    suffix = "" if kind == "speech" else f" [{kind}]"
    return f'{speaker}{suffix}: "{text}"'


class ComicCritiqueMixin(PipelineMixin):
    """Two-stage comprehension critique + routed refine for the comic pipeline."""

    @staticmethod
    def _build_comic_reader_view(k3_output: TaskK3Output) -> str:
        """Assemble the comic exactly as a blind reader sees it.

        Per page, per panel: the art (``shot_description``) plus the lettering
        (balloons/captions in reading order, then SFX). Deliberately excludes the
        source, the A0 character/location appearance briefs, and any style/intent
        — those would un-blind Stage 1. ``shot_description`` may name characters
        the artist draws; the read prompt tells the reader to treat an un-lettered
        name as "a figure to identify from context".
        """
        pages: dict[int, list] = {}
        for panel in k3_output.panels:
            pages.setdefault(panel.page_number, []).append(panel)

        parts: list[str] = []
        for page_number in sorted(pages):
            parts.append(f"=== PAGE {page_number} ===")
            panels = sorted(pages[page_number], key=lambda p: p.panel_number)
            for panel in panels:
                parts.append(f"[Panel {panel.panel_number}]")
                parts.append(f"ART: {panel.shot_description}")
                balloons = sorted(panel.balloons, key=lambda b: b.reading_order)
                if balloons or panel.sfx:
                    parts.append("LETTERING:")
                    for b in balloons:
                        parts.append(f"  - {_balloon_line(b.speaker, b.kind, b.text)}")
                    for s in panel.sfx:
                        parts.append(f"  - SFX: {s.text}")
                else:
                    parts.append("LETTERING: (silent panel)")
            parts.append("")
        return "\n".join(parts).rstrip()

    @staticmethod
    def _build_coverage_guidance(critique: TaskKcCritique) -> str:
        """Render the K1 coverage-recovery guidance block from coverage findings."""
        gaps = [
            f
            for f in critique.findings
            if f.verdict == "genuinely_missing" and f.severity in _ACTIONABLE_SEVERITY
        ]
        lines = []
        for f in gaps:
            fix = f.suggested_fix or f.reader_item
            evidence = f" (source: {f.source_evidence})" if f.source_evidence else ""
            lines.append(f"- [{f.severity}] {fix}{evidence}")
        gap_list = "\n".join(lines) if lines else "  (none)"
        template = load_comic_task_prompt("kc_coverage")
        return template.replace("{coverage_gaps}", gap_list)

    @staticmethod
    def _changed_panel_labels(before: TaskK3Output, after: TaskK3Output) -> list[str]:
        """``'page N panel M'`` for every panel whose script the refine changed.

        Compares by ``(page_number, panel_number)`` so it survives a reorder, and
        by full ``model_dump()`` so any lettering/art edit counts. Used to stamp
        the saved critique with the panels rewritten *after* it was adjudicated.
        """
        before_index = {
            (p.page_number, p.panel_number): p.model_dump() for p in before.panels
        }
        labels: list[str] = []
        for p in after.panels:
            key = (p.page_number, p.panel_number)
            if before_index.get(key) != p.model_dump():
                labels.append(f"page {p.page_number} panel {p.panel_number}")
        return labels

    def _refine_k3_within_budget(
        self,
        current_k3: TaskK3Output,
        current_k2: TaskK2Output,
        clarity: list[ComicCritiqueFinding],
        current_k1: TaskK1Output,
    ) -> TaskK3Output:
        """Clarity-refine the flagged panels, then guard the lettering craft budget.

        The external refine can implement a clarity fix but blow the lettering
        budget — e.g. adding balloons past the ≤3-per-panel cap. We lint
        the result with the same :func:`lint_comic_script` the prompt step runs;
        a *newly introduced* violation (one not already present pre-refine) triggers
        exactly one guided retry, feeding the lint findings into the retry prompt.
        Any violation that survives the retry is logged as a warning and the output
        is kept — never a run failure, matching the warnings-not-failures contract
        of the lint.
        """
        log = _make_step_logger("kc")
        baseline = set(lint_comic_script(current_k2, current_k3))

        refined = run_task_kc_refine_k3(
            k3_output=current_k3,
            clarity_findings=clarity,
            k1_output=current_k1,
            client=self.text_client,
            model=self._model_for("kc_refine"),
            max_output_tokens=self._max_tokens_for("kc_refine"),
        )
        introduced = [
            w for w in lint_comic_script(current_k2, refined) if w not in baseline
        ]
        if not introduced:
            return refined

        log(
            f"  Refine broke the craft budget ({len(introduced)} new violation(s)); "
            "one guided retry with the lint findings..."
        )
        for w in introduced:
            log(f"    - {w}")
        retried = run_task_kc_refine_k3(
            k3_output=refined,
            clarity_findings=clarity,
            k1_output=current_k1,
            client=self.text_client,
            model=self._model_for("kc_refine"),
            max_output_tokens=self._max_tokens_for("kc_refine"),
            lint_warnings=introduced,
        )
        remaining = [
            w for w in lint_comic_script(current_k2, retried) if w not in baseline
        ]
        for w in remaining:
            log(f"  WARNING: refine still over craft budget after retry — {w}")
        return retried

    def run_comic_critique(
        self,
        k1_output: TaskK1Output,
        k2_output: TaskK2Output,
        k3_output: TaskK3Output,
        a0_output: TaskA0Output,
        *,
        k0_output: TaskK0Output | None = None,
        target_beats: int | None = None,
        skip_critique: bool = False,
        critique_rounds: int = 2,
        recover_coverage: bool = False,
    ) -> tuple[TaskK1Output, TaskK2Output, TaskK3Output, TaskKcCritique | None]:
        """Run the comprehension critique-refine loop over the finished comic.

        Returns the (possibly refined) ``(k1, k2, k3, critique)``. The refined
        k1/k2/k3 are saved through to their canonical YAMLs so the downstream
        prompts/images steps pick them up; the critique is saved to
        ``task-kc-critique.yaml``. With ``skip_critique`` the inputs are returned
        unchanged and nothing is written.
        """
        log = _make_step_logger("kc")
        if skip_critique:
            log("Comprehension critique skipped (--skip-critique).")
            return k1_output, k2_output, k3_output, None

        current_k1, current_k2, current_k3 = k1_output, k2_output, k3_output
        critique: TaskKcCritique | None = None
        step = 0

        for round_num in range(1, critique_rounds + 1):
            round_label = (
                f" (round {round_num}/{critique_rounds})" if critique_rounds > 1 else ""
            )

            # Stage 1: blind read (no source).
            log(f"Running Task KC Read: blind comprehension pass{round_label}...")
            reader_view = self._build_comic_reader_view(current_k3)
            reader_report = run_task_kc_read(
                reader_view=reader_view,
                client=self.text_client,
                model=self._model_for("kc_read"),
                max_output_tokens=self._max_tokens_for("kc_read"),
            )
            log(f"  Reader items: {len(reader_report.items)}")

            # Stage 2: source-grounded adjudication.
            step += 1
            log(f"Running Task KC Review: source-grounded adjudication{round_label}...")
            critique = run_task_kc_review(
                source_essay=self.source_essay,
                reader_report=reader_report,
                k1_output=current_k1,
                k0_output=k0_output,
                client=self.text_client,
                model=self._model_for("kc_review"),
                max_output_tokens=self._max_tokens_for("kc_review"),
            )
            self._save_yaml(critique.model_dump(), f"task-kc-{step}-critique.yaml")

            coverage = [
                f
                for f in critique.findings
                if f.verdict == "genuinely_missing"
                and f.severity in _ACTIONABLE_SEVERITY
            ]
            clarity = [
                f
                for f in critique.findings
                if f.verdict == "present_but_unclear"
                and f.severity in _ACTIONABLE_SEVERITY
            ]
            log(
                f"  Findings: {len(critique.findings)} "
                f"| coverage gaps: {len(coverage)} | clarity gaps: {len(clarity)}"
            )

            if not _needs_refinement(critique):
                log("  No actionable gaps — the comic reads clean.")
                break

            # Coverage recovery is structure-changing (re-runs K1->K2->K3), so it
            # takes precedence and we re-critique the new structure next round.
            if recover_coverage and coverage:
                log(
                    f"  Coverage recovery: re-running K1->K2->K3 to close "
                    f"{len(coverage)} gap(s)..."
                )
                guidance = self._build_coverage_guidance(critique)
                key_sequences = k0_output.key_sequences if k0_output else None
                current_k1 = run_task_k1(
                    source_essay=self.source_essay,
                    a0_output=a0_output,
                    client=self.text_client,
                    model=self._model_for("k1"),
                    max_output_tokens=self._max_tokens_for("k1"),
                    target_beats=target_beats,
                    key_sequences=key_sequences,
                    coverage_guidance=guidance,
                )
                self._save_yaml(current_k1.model_dump(), COMIC_OUTPUT_FILES["k1"])
                current_k2 = run_task_k2(
                    k1_output=current_k1,
                    client=self.text_client,
                    model=self._model_for("k2"),
                    max_output_tokens=self._max_tokens_for("k2"),
                )
                self._save_yaml(current_k2.model_dump(), COMIC_OUTPUT_FILES["k2"])
                current_k3 = run_task_k3(
                    k1_output=current_k1,
                    k2_output=current_k2,
                    a0_output=a0_output,
                    client=self.text_client,
                    model=self._model_for("k3"),
                    max_output_tokens=self._max_tokens_for("k3"),
                )
                self._save_yaml(current_k3.model_dump(), COMIC_OUTPUT_FILES["k3"])
                log(
                    f"  Rebuilt: {current_k1.total_beats} beats, "
                    f"{current_k3.total_panels} panels"
                )
                continue

            # Clarity refine: rewrite only the flagged panels, in place on K3.
            if clarity:
                log(f"  Clarity refine: rewriting {len(clarity)} flagged panel(s)...")
                refined_k3 = self._refine_k3_within_budget(
                    current_k3, current_k2, clarity, current_k1
                )
                # This critique was adjudicated against the PRE-refine script. When
                # critique_rounds is exhausted the loop ends right here, so the saved
                # critique would otherwise pose as describing the final k3. Stamp the
                # panels the refine changed so a reviewer knows it predates the
                # rewrite.
                critique.refined_panels = self._changed_panel_labels(
                    current_k3, refined_k3
                )
                current_k3 = refined_k3
                self._save_yaml(current_k3.model_dump(), COMIC_OUTPUT_FILES["k3"])
                continue

            # Only coverage gaps remain, but recovery is off — report and stop.
            if coverage and not recover_coverage:
                log(
                    f"  {len(coverage)} coverage gap(s) found; coverage recovery is "
                    "off. Reported only — pass --critique-recover-coverage or re-run "
                    "`--from k1 --force` after editing the beats."
                )
            break

        if critique is not None:
            self._save_yaml(critique.model_dump(), COMIC_OUTPUT_FILES["kc"])

        return current_k1, current_k2, current_k3, critique
