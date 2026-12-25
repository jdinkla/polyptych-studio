"""Task K1: Comic Beat Selection.

Reads the source story and selects the dramatic beats worth depicting as comic
panels, carrying the dialogue spoken during each beat. Uses the character and
location names of the A0 extraction.
"""

from ..client import TextClient
from ..text_utils import number_paragraphs

from ..models import ComicKeySequence, TaskA0Output, TaskK1Output
from ..prompt_loader import load_comic_task_prompt


def format_characters(a0: TaskA0Output) -> str:
    """The cast as a list; A0 puts the protagonist first in ``characters``."""
    return "\n".join(f"- {ch.name} ({ch.role})" for ch in a0.characters)


def format_locations(a0: TaskA0Output) -> str:
    if not a0.locations:
        return "  (none extracted)"
    return "\n".join(f"- {loc.name} ({loc.role})" for loc in a0.locations)


def _format_target(
    target_beats: int | None, key_sequences: list[ComicKeySequence] | None
) -> str:
    """Render the K0 sizing + per-sequence budget block, or "" when absent."""
    if target_beats is None and not key_sequences:
        return ""
    lines = ["\n## Target (from K0)\n"]
    if target_beats is not None:
        lines.append(
            f"Select approximately **{target_beats} beats** — size the selection "
            f"to this target rather than compressing the story."
        )
    if key_sequences:
        lines.append(
            "\nPace the beats across these story sequences (reading order). Give "
            "each sequence close to its **[budget]** of beats and set each beat's "
            "`sequence_ref` to the sequence number. Do NOT front-load the early "
            "sequences and compress the ending — the final sequences deserve their "
            "full budget:"
        )
        lines.extend(
            f"{i}. [{seq.beat_budget}] {seq.sequence} ({seq.importance})"
            for i, seq in enumerate(key_sequences, start=1)
        )
    return "\n".join(lines)


def run_task_k1(
    source_essay: str,
    a0_output: TaskA0Output,
    client: TextClient,
    model: str,
    max_output_tokens: int | None = None,
    target_beats: int | None = None,
    key_sequences: list[ComicKeySequence] | None = None,
    coverage_guidance: str | None = None,
) -> TaskK1Output:
    """Run Task K1: select the comic beats from the source story.

    Args:
        source_essay: The source story text.
        a0_output: A0 character/location extraction (for entity names).
        client: Text client for generation.
        model: Model string for this task.
        max_output_tokens: Optional max output token limit.
        target_beats: K0's recommended beat count, sizing the selection (None
            falls back to the prompt's own scale heuristic).
        key_sequences: K0's sequences with per-sequence beat budgets; K1 paces
            beats to match each budget and tags beats with sequence_ref.
        coverage_guidance: Optional pre-rendered guidance block (from the KC
            comprehension critique) listing genuinely-missing story information to
            close on a coverage-recovery re-run. Appended to the prompt when set.

    Returns:
        TaskK1Output with the ordered, dialogue-bearing beats.
    """
    system_prompt = load_comic_task_prompt("k1")
    numbered_essay = number_paragraphs(source_essay)
    target_block = _format_target(target_beats, key_sequences)
    guidance_block = f"\n---\n\n{coverage_guidance}\n" if coverage_guidance else ""

    user_prompt = f"""Select the comic beats from the following story.

## Source Story

{numbered_essay}

---

## Characters (from A0)

{format_characters(a0_output)}

## Locations (from A0)

{format_locations(a0_output)}
{target_block}
{guidance_block}
---

Read the whole story, then select the dramatic beats worth depicting as comic
panels, in story (reading) order. Capture the dialogue spoken during each beat,
attributed to the named speaker. Give every beat a concrete, present-tense
visual focus. Use the character and location names above where they apply.

Output the beats in the structured format specified."""

    return client.generate_structured(
        prompt=user_prompt,
        response_schema=TaskK1Output,
        model=model,
        system_instruction=system_prompt,
        max_output_tokens=max_output_tokens,
        task="k1",
    )
