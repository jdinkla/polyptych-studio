"""Task K2: Comic Page & Panel Breakdown.

Paces the K1 beats into pages and panels — the narrative-arc layer. Decides
panel counts, splash pages, page-turn reveals, and shot variety, mapping every
panel back to a K1 beat.
"""

from ..client import TextClient

from ..models import TaskK1Output, TaskK2Output
from ..prompt_loader import load_comic_task_prompt


def _format_beats(k1: TaskK1Output) -> str:
    lines: list[str] = []
    for beat in k1.beats:
        dlg = f"{len(beat.dialogue)} line(s)" if beat.dialogue else "silent"
        chars = ", ".join(beat.characters) if beat.characters else "—"
        lines.append(
            f"- Beat {beat.beat_number} [{beat.dramatic_weight}] @ "
            f"{beat.location or 'unspecified'}: {beat.summary}\n"
            f"    visual focus: {beat.visual_focus}\n"
            f"    characters: {chars} | dialogue: {dlg}"
        )
    return "\n".join(lines)


def run_task_k2(
    k1_output: TaskK1Output,
    client: TextClient,
    model: str,
    max_output_tokens: int | None = None,
) -> TaskK2Output:
    """Run Task K2: break the K1 beats into comic pages and panels.

    Args:
        k1_output: The selected beats from K1.
        client: Text client for generation.
        model: Model string for this task.
        max_output_tokens: Optional max output token limit.

    Returns:
        TaskK2Output with the page/panel breakdown.
    """
    system_prompt = load_comic_task_prompt("k2")

    user_prompt = f"""Break the following beats into comic pages and panels.

## Work

Title: {k1_output.title}
Logline: {k1_output.logline}
Setting: {k1_output.setting_summary}
Total beats: {k1_output.total_beats}

## Beats (story order)

{_format_beats(k1_output)}

---

Pace these beats into pages and panels. Cover every beat with at least one
panel (`beat_ref`), keep panels in story order, vary the shot sizes, reserve
splash/large panels for climax and key beats, and use page-turn reveals
deliberately. Give each page a concrete layout label consistent with the panel
emphasis you assign.

Output the breakdown in the structured format specified."""

    return client.generate_structured(
        prompt=user_prompt,
        response_schema=TaskK2Output,
        model=model,
        system_instruction=system_prompt,
        max_output_tokens=max_output_tokens,
        task="k2",
    )
