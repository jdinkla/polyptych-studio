"""Task K3: Comic Panel Script & Lettering.

For every panel in the K2 breakdown, writes the art (shot description) and the
lettering (balloons, captions, SFX), condensing source dialogue to balloon size.
"""

from ..client import TextClient

from ..models import TaskA0Output, TaskK1Output, TaskK2Output, TaskK3Output
from ..prompt_loader import load_comic_task_prompt


def _format_beats(k1: TaskK1Output) -> str:
    lines: list[str] = []
    for beat in k1.beats:
        lines.append(
            f"### Beat {beat.beat_number} @ {beat.location or 'unspecified'} "
            f"(paragraphs {', '.join(map(str, beat.paragraph_refs)) or 'unknown'})"
        )
        lines.append(f"Summary: {beat.summary}")
        lines.append(f"Visual focus: {beat.visual_focus}")
        if beat.dialogue:
            lines.append("Dialogue:")
            for d in beat.dialogue:
                tag = f" ({d.delivery})" if d.delivery != "normal" else ""
                lines.append(f"  - {d.speaker}{tag}: {d.line}")
        else:
            lines.append("Dialogue: (silent)")
        lines.append("")
    return "\n".join(lines)


def _format_pages(k2: TaskK2Output) -> str:
    lines: list[str] = []
    for page in k2.pages:
        lines.append(
            f"### Page {page.page_number} — {page.narrative_function} "
            f"(layout: {page.layout}"
            f"{', page-turn reveal' if page.page_turn_reveal else ''})"
        )
        for panel in page.panels:
            lines.append(
                f"  - Panel {panel.panel_number}: beat {panel.beat_ref}, "
                f"{panel.shot_size}, {panel.emphasis} — {panel.purpose}"
            )
        lines.append("")
    return "\n".join(lines)


def _format_characters(a0: TaskA0Output) -> str:
    lines = []
    for ch in a0.characters:
        lines.append(f"- {ch.name} ({ch.role}): {ch.appearance.clothing}")
        for phase in ch.appearance_phases or []:
            lines.append(
                f"    - {phase.phase_name}, from paragraph {phase.from_paragraph}: "
                f"{phase.appearance.clothing}; hair: {phase.appearance.hair}"
            )
    return "\n".join(lines)


def _format_locations(a0: TaskA0Output) -> str:
    lines = []
    for loc in a0.locations:
        app = loc.appearance
        lines.append(f"- {loc.name}: {app.time_of_day_default}; {app.lighting}")
        for phase in loc.appearance_phases or []:
            lines.append(
                f"    - {phase.phase_name}, from paragraph {phase.from_paragraph}: "
                f"{phase.appearance.time_of_day_default}; {phase.appearance.lighting}; "
                f"{', '.join(phase.appearance.key_objects)}"
            )
    return "\n".join(lines) or "(none)"


def _format_props(a0: TaskA0Output) -> str:
    return "\n".join(f"- {p.name}: {p.appearance}" for p in a0.props) or "(none)"


def run_task_k3(
    k1_output: TaskK1Output,
    k2_output: TaskK2Output,
    a0_output: TaskA0Output,
    client: TextClient,
    model: str,
    max_output_tokens: int | None = None,
) -> TaskK3Output:
    """Run Task K3: script every panel's art and lettering.

    Args:
        k1_output: The K1 beats (for dialogue and visual focus).
        k2_output: The K2 page/panel breakdown (what to script).
        a0_output: The cast, locations and props, whose names the script has to
            use and whose default look it may deviate from.
        client: Text client for generation.
        model: Model string for this task.
        max_output_tokens: Optional max output token limit.

    Returns:
        TaskK3Output with one script per panel.
    """
    system_prompt = load_comic_task_prompt("k3")

    user_prompt = f"""Script every panel in the following comic breakdown.

## Page & Panel Breakdown (K2)

{_format_pages(k2_output)}

## Beats (K1) — source content and dialogue for each panel's beat_ref

{_format_beats(k1_output)}

## Characters and their default clothing (from A0)

{_format_characters(a0_output)}

## Locations and their default time and light (from A0)

{_format_locations(a0_output)}

## Props (from A0)

{_format_props(a0_output)}

---

For every panel in the breakdown (in page/panel order), write the art
(`shot_description`, no lettering text) honoring its shot size and the beat's
visual focus, and the lettering (`balloons`, `sfx`) condensed to balloon size
and faithful to the source dialogue above. Use the character, location and
prop names exactly as listed: each panel's reference sheets are found by name.

Output the panel scripts in the structured format specified."""

    return client.generate_structured(
        prompt=user_prompt,
        response_schema=TaskK3Output,
        model=model,
        system_instruction=system_prompt,
        max_output_tokens=max_output_tokens,
        task="k3",
    )
