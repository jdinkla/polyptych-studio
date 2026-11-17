"""Task 7: Image Prompt Generation."""

from pathlib import Path

import yaml

from ..client import TextClient
from ..models import (
    CharacterSheet,
    ImagePrompt,
    ImagePromptDraft,
    ImagePromptSections,
    SlideImagePrompt,
    SlideSpec,
    Task1Output,
    Task2Output,
    Task5Output,
    Task6Output,
    Task7Draft,
    Task7Output,
)
from ..prompt_loader import load_task_prompt, load_provider_guidelines
from ..text_utils import dump_yaml, fold_negatives_into_prompt


# Layout-specific text placement guidelines
LAYOUT_TEXT_PLACEMENT = {
    "split_horizontal": {
        "headline": "large serif bold, drop shadow, bottom-left (40% width)",
        "body": "medium serif, bottom text area (60% width)",
    },
    "split_vertical": {
        "headline": "large serif bold, text column top",
        "body": "medium serif, text column below headline",
    },
    "full_bleed": {
        "headline": "large white serif bold, drop shadow, lower third left-aligned",
        "body": "medium serif, lower third below headline",
    },
    "typography_focused": {
        "headline": "extra-large serif bold, centered, drop shadow",
        "body": "medium serif, centered below headline",
    },
    "comparison": {
        "headline": "large serif bold, top center spanning both halves",
        "body": "medium serif, in respective columns",
    },
    "infographic": {
        "headline": "large serif bold, text column top",
        "body": "medium serif, text column",
    },
}


# Fallback callout treatment when the task5 design system does not define one
# (special_techniques entry "callout_treatment" with a visual_spec).
DEFAULT_CALLOUT_TREATMENT = (
    "visually distinct boxed pull-quote, bold accent-color treatment, "
    "set apart from body text"
)


def resolve_callout_treatment(task5_output: Task5Output | None) -> str:
    """Extract the design system's callout treatment, with a safe fallback."""
    if task5_output is not None:
        for technique in task5_output.design_system.special_techniques:
            if technique.technique == "callout_treatment" and technique.visual_spec:
                return technique.visual_spec
    return DEFAULT_CALLOUT_TREATMENT


_QUOTE_MARKS = '"\u201c\u201d'


def strip_wrapping_quotes(text: str) -> str:
    """Remove one pair of quotation marks that wraps the whole text.

    ``build_text_elements`` puts its own quotation marks around every string,
    so a quote that task6 already wrapped would come out as ``""text""``.
    Text with quotation marks inside it (dialogue within a longer passage) is
    left alone: there the marks belong to the wording.
    """
    stripped = text.strip()
    if (
        len(stripped) >= 2
        and stripped[0] in _QUOTE_MARKS
        and stripped[-1] in _QUOTE_MARKS
        and not any(mark in stripped[1:-1] for mark in _QUOTE_MARKS)
    ):
        return stripped[1:-1].strip()
    return text


def build_text_elements(
    slide: SlideSpec,
    callout_treatment: str | None = None,
) -> str:
    """Build the text_elements section for a slide following Nano-Banana Pro format.

    Args:
        slide: The slide specification from Task 6.
        callout_treatment: The design system's visual treatment for callouts
            (``resolve_callout_treatment``). Falls back to a generic
            distinct treatment when None.

    Returns:
        Formatted text_elements string with text in quotes and placement info.
    """
    layout_pattern = slide.layout.pattern
    placement = LAYOUT_TEXT_PLACEMENT.get(
        layout_pattern, LAYOUT_TEXT_PLACEMENT["full_bleed"]
    )

    elements = []

    # Add headline
    if slide.content.headline:
        elements.append(
            f'HEADLINE: "{slide.content.headline}" - {placement["headline"]}'
        )

    # Add subheadline if present
    if slide.content.subheadline:
        elements.append(
            f'SUBHEADLINE: "{slide.content.subheadline}" - medium serif, below headline'
        )

    # Add body text if present
    if slide.content.body_text:
        elements.append(f'BODY: "{slide.content.body_text}" - {placement["body"]}')

    # Add quote if present
    if slide.content.quote:
        quote = strip_wrapping_quotes(slide.content.quote)
        elements.append(f'QUOTE: "{quote}" - italic serif, emphasized')

    # Add callout if present — baked into the image with the design system's
    # distinct callout treatment (previously omitted entirely).
    if slide.content.callout:
        treatment = callout_treatment or DEFAULT_CALLOUT_TREATMENT
        callout = strip_wrapping_quotes(slide.content.callout)
        elements.append(f'CALLOUT: "{callout}" - {treatment}')

    # Add labels if present
    if slide.content.labels:
        for label in slide.content.labels:
            elements.append(
                f'LABEL: "{label}" - small bold sans-serif, near relevant element'
            )

    return "\n".join(elements)


def assemble_full_prompt(sections: ImagePromptSections) -> str:
    """Assemble the final image prompt deterministically from its sections.

    The model writes each prompt once (as sections); this builds the
    ``full_prompt`` that image generation consumes, eliminating the
    near-verbatim duplication and transcription drift of having the LLM write
    both representations.
    """
    parts: list[str] = [
        f"GOAL: {sections.goal}",
        f"SUBJECT: {sections.subject}",
        f"COMPOSITION: {sections.composition}",
    ]
    if sections.spatial_relationships:
        parts.append(f"SPATIAL RELATIONSHIPS: {sections.spatial_relationships}")
    parts.append(f"SETTING: {sections.setting}")
    parts.append(f"LIGHTING: {sections.lighting}")
    if sections.text_elements:
        parts.append(f"TEXT ELEMENTS:\n{sections.text_elements}")
    parts.append(f"STYLE: {sections.style}")
    parts.append(f"FIDELITY: {sections.fidelity}")
    parts.append(f"CONSISTENCY: {sections.consistency}")
    return "\n\n".join(parts)


def finalize_draft(
    draft: ImagePromptDraft,
    slide: SlideSpec | None,
    visuals_only: bool,
    callout_treatment: str | None,
) -> ImagePrompt:
    """Turn an LLM draft into the final ImagePrompt.

    Injects the pre-computed text elements (code-authored, not model-echoed)
    and assembles ``full_prompt`` from the sections.
    """
    sections = draft.sections
    if visuals_only:
        sections.text_elements = None
    elif slide is not None:
        sections.text_elements = build_text_elements(slide, callout_treatment) or None
    return ImagePrompt(
        full_prompt=fold_negatives_into_prompt(
            assemble_full_prompt(sections),
            draft.generation_notes.negative_prompts,
        ),
        sections=sections,
        generation_notes=draft.generation_notes,
    )


def format_character_canon(canon: list[CharacterSheet]) -> str:
    """Render the character canon block injected into the task7 LLM context."""
    lines = "\n".join(f"- {sheet.identity_lock_line()}" for sheet in canon)
    return f"""
## Character Canon (fiction — locked identities)

The following canonical character descriptions come from the source analysis
(task2). They are the single source of truth for how each character looks.

{lines}

How to use them:
- Use these exact names in characters_in_frame; the pipeline matches on the
  name to apply the identity lock. A parenthetical for position/state after
  the name is fine, e.g. "Mina Harker (doorway, nervous)".
- Copy each character's description verbatim into the CONSISTENCY section of
  every slide where that character appears, so the character looks the same
  from slide to slide. Keep faces, hair, builds, and costumes as written
  rather than paraphrasing, restyling, or re-inventing them.
"""


def inject_character_locks(
    image_prompt: ImagePrompt,
    characters_in_frame: list[str] | None,
    canon: list[CharacterSheet],
) -> None:
    """Deterministically embed canonical descriptions into a slide prompt.

    For every canon character matched in ``characters_in_frame`` (entries may
    carry parentheticals like "Name (doorway)"), ensure the character's
    ``identity_lock_line()`` appears verbatim in ``full_prompt``. Lines the
    LLM already copied verbatim are not duplicated. No-op without matches,
    so non-fiction slides are untouched.
    """
    if not characters_in_frame or not canon:
        return

    def in_frame(name: str) -> bool:
        # Per-entry prefix match (case-insensitive): "Mina Harker (doorway)"
        # matches canon name "Mina Harker", but a name appearing only inside
        # another entry's parenthetical does not.
        return any(
            entry.strip().lower().startswith(name.lower())
            for entry in characters_in_frame
        )

    missing = [
        sheet.identity_lock_line()
        for sheet in canon
        if in_frame(sheet.name)
        and sheet.identity_lock_line() not in image_prompt.full_prompt
    ]
    if missing:
        lock_block = (
            "\n\nCHARACTER IDENTITY LOCK (canonical, identical on every slide):\n"
        )
        lock_block += "\n".join(f"- {line}" for line in missing)
        image_prompt.full_prompt += lock_block


def apply_character_canon(
    task7_output: Task7Output,
    task6_output: Task6Output,
    canon: list[CharacterSheet] | None,
) -> None:
    """Inject identity locks into all slide prompts based on task6 framing."""
    if not canon:
        return
    frames = {
        slide.number: slide.visual.image_spec.characters_in_frame
        for slide in task6_output.slides
    }
    for slide_prompt in task7_output.slide_prompts:
        inject_character_locks(
            slide_prompt.image_prompt,
            frames.get(slide_prompt.slide_number),
            canon,
        )


def finalize_local_draft(
    output_dir: str | Path,
    provider: str | None = None,
    visuals_only: bool = False,
) -> Task7Output:
    """Finalize a locally authored task7 draft in ``output_dir``.

    Local (skill) runs write ``task7-prompts.yaml`` the way the task template
    asks: sections and generation notes only. This applies the same
    post-processing as ``run_task_07`` (text elements, ``full_prompt``
    assembly, negatives, character identity locks) and rewrites the file as a
    ``Task7Output``. Safe to run again on an already finalized file.
    """
    out = Path(output_dir)

    def load(name: str) -> dict:
        return yaml.safe_load((out / name).read_text())

    raw = load("task7-prompts.yaml")
    recorded_provider = raw.pop("prompt_provider", None)
    draft = Task7Draft.model_validate(raw)
    task5_output = Task5Output.model_validate(load("task5-design.yaml"))
    task6_output = Task6Output.model_validate(load("task6-slides.yaml"))
    slides = {slide.number: slide for slide in task6_output.slides}
    treatment = resolve_callout_treatment(task5_output)

    result = Task7Output(
        slide_prompts=[
            SlideImagePrompt(
                slide_number=item.slide_number,
                image_prompt=finalize_draft(
                    item.image_prompt,
                    slides.get(item.slide_number),
                    visuals_only,
                    treatment,
                ),
            )
            for item in draft.slide_prompts
        ],
        prompt_provider=provider or recorded_provider,
    )
    if (out / "task2-analysis.yaml").exists():
        task2_output = Task2Output.model_validate(load("task2-analysis.yaml"))
        apply_character_canon(result, task6_output, task2_output.character_canon)

    (out / "task7-prompts.yaml").write_text(dump_yaml(result))
    return result


def run_task_07(
    task1_output: Task1Output,
    task5_output: Task5Output,
    task6_output: Task6Output,
    client: TextClient,
    model: str,
    visuals_only: bool = False,
    style_prompt: str | None = None,
    provider: str = "gemini",
    max_output_tokens: int | None = None,
    character_canon: list[CharacterSheet] | None = None,
) -> Task7Output:
    """Run Task 7: Image Prompt Generation.

    Transforms slide specifications into image prompts optimized for the
    target provider, following the Nano-Banana Pro methodology.

    Args:
        task1_output: Output from Task 1 (genre classification).
        task5_output: Output from Task 5 (design system).
        task6_output: Output from Task 6 (slide specifications).
        client: The Gemini client for text generation.
        model: The model to use for generation.
        visuals_only: If True, generate prompts without text elements.
        style_prompt: Optional style transfer prompt to customize visual style.
        provider: Target image generation provider (gemini, openai, xai).
        character_canon: Canonical character sheets from task2 (fiction only).
            Injected into the LLM context and enforced verbatim in post-
            processing on every slide where the character is in frame.

    Returns:
        Task7Output with image prompts for all slides.
    """
    # Load the task prompt template
    system_prompt = load_task_prompt(7)

    # Load provider-specific best practices
    provider_guidelines = load_provider_guidelines(provider)
    if provider_guidelines:
        system_prompt += (
            f"\n\n## Provider-Specific Guidelines ({provider})\n\n{provider_guidelines}"
        )

    # Format design system as YAML
    design_system_yaml = dump_yaml(task5_output.design_system)

    # Generate image prompts for all slides in a single call
    slides_yaml = dump_yaml([s.model_dump() for s in task6_output.slides])

    # Inject the canonical character sheets for fiction sources
    if character_canon:
        system_prompt += "\n\n" + format_character_canon(character_canon)

    # Get presentation title from first slide
    title = (
        task6_output.slides[0].content.headline if task6_output.slides else "Untitled"
    )
    total_slides = len(task6_output.slides)

    # Format the user prompt
    user_prompt = f"""Please generate image prompts for all slides in this presentation.

## Presentation Context

Genre: {task1_output.genre}
Title: {title}
Total slides: {total_slides}

## Design System (from Task 5)

{design_system_yaml}

## Slide Specifications (from Task 6)

{slides_yaml}

---

Generate image prompts for all slides in the structured format specified in the system instructions.
Follow the Nano-Banana Pro methodology and keep the slides visually consistent across the presentation.

Write each prompt once, as sections only. The pipeline assembles full_prompt from your sections
and injects the pre-computed text elements (headline, body, quote, callout) into each slide, so:
- leave full_prompt out
- set text_elements to null
- keep text-related terms ("text", "letters", "words", "typography") out of negative_prompts,
  because they would tell the image model to suppress the text the pipeline bakes in"""

    # Add visuals-only instructions if enabled
    if visuals_only:
        user_prompt += """

## Visuals-Only Mode

This run produces pure visual images with no text in them, for use as backgrounds. The pipeline
injects no text elements in this mode, which changes the negative_prompts rule above:
- leave text, headlines, subtitles, and labels out of every section
- leave out text placement zones and typography
- add "text", "letters", "words", "typography", "captions", "labels" to negative_prompts,
  so the image model does not invent lettering of its own"""

    # Add custom style transfer instructions if provided
    if style_prompt:
        user_prompt += f"""

## Custom Style Transfer Instructions

Apply the following style preset to every image prompt. Where it differs from the design
system's default visual style, the preset takes precedence.

{style_prompt}

---
When writing the STYLE section of each image prompt, put this preset ahead of the design
system's visual_style settings.

## Style Identity (the same on every slide)

Each slide's image is generated separately, so a style element missing from one slide's
sections is missing from that image. Keep these identical on every slide:
- Medium and technique (if the preset is ink wash, every slide is ink wash, with no digital rendering)
- Color palette (if it is black and white, every slide is black and white, without accent colors)
- Texture and grain (if it has vintage grain, every slide keeps it rather than turning "cinematic" or "sharp")
- Era (if it is 1920s, every slide is 1920s, not modern)
- Character rendering (if characters are drawn in silent-film style, all of them are)
- The preset's forbidden elements in negative_prompts

For each slide, go back to the preset above and carry over:
1. the same style descriptors in STYLE
2. the same texture in FIDELITY
3. the same forbidden elements in negative_prompts

Hero shots, climax scenes, and resolution slides are where drift toward a modern look
usually sets in; hold them to the same style as the rest.

## Composition Variety (different from slide to slide)

The style stays fixed while the composition changes, because a deck in which every slide
looks the same loses its audience. Vary per slide:
- **Subject matter**: a different primary subject each time, not the same object or scene type again
- **Scale and framing**: rotate between close-up, medium shot, wide/establishing, and overhead/plan view
- **Composition approach**: alternate between object isolation, environmental scene, human gesture/action, and abstract/textural
- **Spatial depth**: mix shallow (a single object in space) with deep (layered foreground, midground, background)
- **Tonal balance**: vary how much of the frame is dark, light, or high-contrast, within the tonal
  range that the preset and the design system set. The preset decides that range: under a preset
  that keeps every slide dark, such as a noir look, all slides stay dark and the variation lies in
  how much light breaks into the frame.

No two consecutive slides share both the same primary subject type and the same framing/scale.
If slide 5 is a close-up of a ceramic object, slide 6 changes the subject, the framing, or both."""

    # Generate structured output (high token limit for 13+ slides with detailed prompts)
    draft = client.generate_structured(
        prompt=user_prompt,
        response_schema=Task7Draft,
        model=model,
        system_instruction=system_prompt,
        max_output_tokens=max_output_tokens,
        task="task7",
    )

    # Assemble final prompts: inject pre-computed text elements and build
    # full_prompt deterministically from the model's sections.
    slides_by_number = {slide.number: slide for slide in task6_output.slides}
    callout_treatment = resolve_callout_treatment(task5_output)
    result = Task7Output(
        slide_prompts=[
            SlideImagePrompt(
                slide_number=draft_prompt.slide_number,
                image_prompt=finalize_draft(
                    draft_prompt.image_prompt,
                    slides_by_number.get(draft_prompt.slide_number),
                    visuals_only,
                    callout_treatment,
                ),
            )
            for draft_prompt in draft.slide_prompts
        ]
    )

    # Enforce verbatim identity locks regardless of how well the LLM copied.
    apply_character_canon(result, task6_output, character_canon)

    return result


def run_task_07_single_slide(
    slide_spec: dict,
    task1_output: Task1Output,
    task5_output: Task5Output,
    slide_number: int,
    total_slides: int,
    title: str,
    client: TextClient,
    model: str,
    visuals_only: bool = False,
    style_prompt: str | None = None,
    provider: str = "gemini",
    character_canon: list[CharacterSheet] | None = None,
) -> SlideImagePrompt:
    """Run Task 7 for a single slide (alternative approach for large presentations).

    Args:
        slide_spec: Single slide specification from Task 6.
        task1_output: Output from Task 1 (genre classification).
        task5_output: Output from Task 5 (design system).
        slide_number: Current slide number.
        total_slides: Total number of slides.
        title: Presentation title.
        client: The Gemini client for text generation.
        model: The model to use for generation.
        visuals_only: If True, generate prompts without text elements.
        style_prompt: Optional style transfer prompt to customize visual style.
        provider: Target image generation provider (gemini, openai, xai).
        character_canon: Canonical character sheets from task2 (fiction only).

    Returns:
        SlideImagePrompt with image prompt for the slide.
    """
    # Load the task prompt template
    system_prompt = load_task_prompt(7)

    # Load provider-specific best practices
    provider_guidelines = load_provider_guidelines(provider)
    if provider_guidelines:
        system_prompt += (
            f"\n\n## Provider-Specific Guidelines ({provider})\n\n{provider_guidelines}"
        )

    # Inject the canonical character sheets for fiction sources
    if character_canon:
        system_prompt += "\n\n" + format_character_canon(character_canon)

    # Format design system as YAML
    design_system_yaml = dump_yaml(task5_output.design_system)

    # Format slide spec as YAML
    slide_spec_yaml = dump_yaml(slide_spec)

    # Format the user prompt
    user_prompt = f"""Please generate an image prompt for the following slide.

## Presentation Context

Genre: {task1_output.genre}
Title: {title}
Slide number: {slide_number}
Total slides: {total_slides}

## Design System (from Task 5)

{design_system_yaml}

## Slide Specification (from Task 6)

{slide_spec_yaml}

---

Generate the image prompt in the structured format specified in the system instructions.
Follow the Nano-Banana Pro methodology.

Write the prompt once, as sections only. The pipeline assembles full_prompt from your sections
and injects the pre-computed text elements (headline, body, quote, callout) for this slide, so:
- leave full_prompt out
- set text_elements to null
- keep text-related terms out of negative_prompts, because they would tell the image model
  to suppress the text the pipeline bakes in"""

    # Add visuals-only instructions if enabled
    if visuals_only:
        user_prompt += """

## Visuals-Only Mode

This run produces a pure visual image with no text in it, for use as a background. The pipeline
injects no text elements in this mode, which changes the negative_prompts rule above:
- leave text, headlines, subtitles, and labels out of every section
- add "text", "letters", "words", "typography", "captions", "labels" to negative_prompts,
  so the image model does not invent lettering of its own"""

    # Add custom style transfer instructions if provided
    if style_prompt:
        user_prompt += f"""

## Custom Style Transfer Instructions

Apply the following style preset to this image prompt. Where it differs from the design
system's default visual style, the preset takes precedence.

{style_prompt}

---
When writing the STYLE section of this image prompt, put this preset ahead of the design
system's visual_style settings.

## Style Identity (slide {slide_number} of {total_slides})

This slide is generated on its own but belongs to a deck that shares one style identity,
so give it the same identity as the first slides:
- the same medium/technique, color palette, texture/grain, and era
- the same character rendering conventions
- the same forbidden elements in negative_prompts

Later slides are where drift toward a modern look tends to set in; keep this one in the
preset's style whatever its position in the deck.

## Composition Variety (different from adjacent slides)

Keep the style identity and make the composition distinct from the neighbouring slides,
so the deck does not repeat itself:
- a different primary subject than the previous slide
- a different scale/framing (close-up, medium, wide, overhead)
- a different tonal balance (darker, lighter, or higher-contrast) from the adjacent slides,
  within the tonal range that the preset and the design system set. The preset decides that
  range: under a preset that keeps every slide dark, such as a noir look, this slide stays
  dark too and differs in how much light breaks into the frame."""

    # Generate structured output for single prompt
    draft = client.generate_structured(
        prompt=user_prompt,
        response_schema=ImagePromptDraft,
        model=model,
        system_instruction=system_prompt,
        task="task7",
    )

    # Inject pre-computed text elements and assemble full_prompt from sections.
    spec_model = SlideSpec.model_validate(slide_spec)
    result = finalize_draft(
        draft,
        spec_model,
        visuals_only,
        resolve_callout_treatment(task5_output),
    )

    # Enforce verbatim identity locks regardless of how well the LLM copied.
    if character_canon:
        inject_character_locks(
            result,
            spec_model.visual.image_spec.characters_in_frame,
            character_canon,
        )

    return SlideImagePrompt(slide_number=slide_number, image_prompt=result)
