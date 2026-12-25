"""Task KC: two-stage comprehension critique for the comic pipeline.

The critique is deliberately *asymmetric*:

- **Stage 1 — blind reader** (:func:`run_task_kc_read`): an independent LLM sees
  only the comic as a reader would (the ordered panel art + lettering, built by
  the pipeline mixin), NOT the source. It reports what it understood and what it
  couldn't follow. Its confusion is the signal.
- **Stage 2 — source-grounded reviewer** (:func:`run_task_kc_review`): a second
  LLM gets the blind reader's report PLUS the source (and the K0/K1 coverage
  context) and adjudicates each item — genuinely missing (coverage → K1),
  present-but-unclear (clarity → K3), reader error, or acceptable omission.

:func:`run_task_kc_refine_k3` applies the clarity findings, rewriting only the
flagged panels. Coverage findings are fed back into K1 by the mixin (see
``pipeline_comic_critique``).
"""

from ..client import TextClient
from ..text_utils import dump_yaml, number_paragraphs

from ..models import (
    ComicCritiqueFinding,
    ComicReaderReport,
    TaskK0Output,
    TaskK1Output,
    TaskK3Output,
    TaskKcCritique,
)
from ..prompt_loader import load_comic_task_prompt


def _needs_refinement(critique: TaskKcCritique) -> bool:
    """True when the critique has at least one actionable (non-minor) gap.

    Only ``genuinely_missing`` (coverage) and ``present_but_unclear`` (clarity)
    findings drive refinement, and only when their severity is critical or
    important — ``minor``, ``reader_error`` and ``acceptable_omission`` never do.
    """
    actionable = {"genuinely_missing", "present_but_unclear"}
    return any(
        f.verdict in actionable and f.severity in ("critical", "important")
        for f in critique.findings
    )


def run_task_kc_read(
    reader_view: str,
    client: TextClient,
    model: str,
    max_output_tokens: int | None = None,
) -> ComicReaderReport:
    """Stage 1: blind read of the comic (no source).

    Args:
        reader_view: The comic as a reader sees it — ordered pages/panels with
            the art described and every balloon/caption/SFX transcribed. Built by
            the pipeline mixin from the K3 script; deliberately excludes any
            source text or A0 identity briefs.
        client: Text client for generation.
        model: Model string for this task.
        max_output_tokens: Optional max output token limit.

    Returns:
        ComicReaderReport — the reader's synopsis and their questions/observations.
    """
    system_prompt = load_comic_task_prompt("kc_read")

    user_prompt = f"""Read the following finished comic, top to bottom, and report
what you understood and what you couldn't follow.

## THE COMIC

{reader_view}

---

Provide your reconstructed synopsis and your questions/observations in the
structured format specified. You have NOT seen any source story — report any gap
a reader couldn't bridge from the page alone."""

    return client.generate_structured(
        prompt=user_prompt,
        response_schema=ComicReaderReport,
        model=model,
        system_instruction=system_prompt,
        max_output_tokens=max_output_tokens,
        task="kc_read",
    )


def run_task_kc_review(
    source_essay: str,
    reader_report: ComicReaderReport,
    k1_output: TaskK1Output,
    client: TextClient,
    model: str,
    k0_output: TaskK0Output | None = None,
    max_output_tokens: int | None = None,
) -> TaskKcCritique:
    """Stage 2: adjudicate the blind reader's report against the source.

    Args:
        source_essay: The source story text.
        reader_report: Stage-1 blind-reader output.
        k1_output: The beats the comic actually selected (coverage context).
        client: Text client for generation.
        model: Model string for this task.
        k0_output: Optional K0 key-sequence checklist (coverage context).
        max_output_tokens: Optional max output token limit.

    Returns:
        TaskKcCritique — adjudicated findings routed to k1 / k3 / none.
    """
    system_prompt = load_comic_task_prompt("kc_review")
    numbered_essay = number_paragraphs(source_essay)
    reader_yaml = dump_yaml(reader_report)
    beats_yaml = dump_yaml(k1_output)
    sequences_yaml = (
        dump_yaml(k0_output) if k0_output is not None else "  (no K0 output)\n"
    )

    user_prompt = f"""Adjudicate the blind reader's report against the source story.

## Blind Reader's Report

```yaml
{reader_yaml}```

---

## Source Story

{numbered_essay}

---

## K0 Key Sequences (coverage checklist)

```yaml
{sequences_yaml}```

---

## K1 Beats (what the comic selected)

```yaml
{beats_yaml}```

---

For each reader item, decide the verdict, cite source evidence, and route the fix
(k1 for coverage, k3 for clarity, none otherwise) as described in the system
instructions. Carry the reader's synopsis into the `synopsis` field."""

    return client.generate_structured(
        prompt=user_prompt,
        response_schema=TaskKcCritique,
        model=model,
        system_instruction=system_prompt,
        max_output_tokens=max_output_tokens,
        task="kc_review",
    )


def run_task_kc_refine_k3(
    k3_output: TaskK3Output,
    clarity_findings: list[ComicCritiqueFinding],
    k1_output: TaskK1Output,
    client: TextClient,
    model: str,
    max_output_tokens: int | None = None,
    lint_warnings: list[str] | None = None,
) -> TaskK3Output:
    """Apply clarity findings: rewrite only the flagged panels.

    Returns the complete corrected K3 script (every panel, same page/panel order);
    unflagged panels are preserved verbatim. Coverage gaps are NOT handled here.

    Args:
        k3_output: The current panel script.
        clarity_findings: The exact ``present_but_unclear`` findings to act on
            (the caller decides which are actionable, e.g. by severity).
        k1_output: K1 beats, so fixes stay faithful to the intended beat.
        client: Text client for generation.
        model: Model string for this task.
        max_output_tokens: Optional max output token limit.
        lint_warnings: Craft-budget violations from a prior refine attempt (from
            ``lint_comic_script``). When supplied, this is a *guided retry*: the
            prompt names the over-budget panels and asks the model to bring them
            back within budget while keeping the clarity fixes. ``None`` on the
            first attempt.

    Returns:
        Corrected TaskK3Output.
    """
    system_prompt = load_comic_task_prompt("kc_refine")
    k3_yaml = dump_yaml(k3_output)
    beats_yaml = dump_yaml(k1_output)
    findings_yaml = dump_yaml({"findings": [f.model_dump() for f in clarity_findings]})

    lint_block = ""
    if lint_warnings:
        joined = "\n".join(f"  - {w}" for w in lint_warnings)
        lint_block = f"""

---

## Craft-Budget Violations From Your Last Attempt (fix these too)

An automated lint of your previous rewrite found lettering that broke the craft
budget:

{joined}

Bring exactly those panels back within budget — **at most 3 balloons per panel,
each ≤ ~18 words** — WITHOUT undoing the clarity fixes above. Prefer merging or
cutting balloons, rewording into fewer/shorter lines, folding narration into one
caption, or moving a line to an adjacent panel; do not simply keep the extra
balloons."""

    user_prompt = f"""Rewrite ONLY the flagged panels for clarity, returning the
complete corrected K3 script.

## Current K3 Panel Script

```yaml
{k3_yaml}```

---

## Clarity Findings (present_but_unclear)

```yaml
{findings_yaml}```

---

## K1 Beats (for faithful dialogue / visual focus)

```yaml
{beats_yaml}```
{lint_block}

---

Apply each finding's `suggested_fix` to its `page_ref`/`panel_ref` panel only.
Copy every other panel through verbatim and keep `total_panels` and all
page/panel numbers unchanged. Output the full corrected TaskK3Output."""

    return client.generate_structured(
        prompt=user_prompt,
        response_schema=TaskK3Output,
        model=model,
        system_instruction=system_prompt,
        max_output_tokens=max_output_tokens,
        task="kc_refine",
    )
