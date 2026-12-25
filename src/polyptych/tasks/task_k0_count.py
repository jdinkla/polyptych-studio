"""Task K0: Comic Beat-Count Estimation.

Reads the source story and sizes the adaptation: recommends a target beat count
scaled to the story's length and density, plus the major sequences K1 must
cover. Uses the A0 extraction (character & location names) as a complexity
signal and feeds its count into K1.
"""

from ..client import TextClient
from ..text_utils import number_paragraphs

from ..models import TaskA0Output, TaskK0Output
from ..prompt_loader import load_comic_task_prompt


def _format_entities(a0: TaskA0Output) -> str:
    char_count = len(a0.characters)
    loc_count = len(a0.locations)
    chars = ", ".join(c.name for c in a0.characters)
    locs = ", ".join(loc.name for loc in a0.locations) or "(none extracted)"
    return f"Characters ({char_count}): {chars}\nLocations ({loc_count}): {locs}"


def run_task_k0(
    source_essay: str,
    a0_output: TaskA0Output,
    client: TextClient,
    model: str,
    max_output_tokens: int | None = None,
) -> TaskK0Output:
    """Run Task K0: estimate the target beat count for the comic adaptation.

    Args:
        source_essay: The source story text.
        a0_output: A0 character/location extraction (complexity signal).
        client: Text client for generation.
        model: Model string for this task.
        max_output_tokens: Optional max output token limit.

    Returns:
        TaskK0Output with the recommended beat count and coverage checklist.
    """
    system_prompt = load_comic_task_prompt("k0")
    numbered_essay = number_paragraphs(source_essay)

    user_prompt = f"""Size the following story for comic adaptation.

## Source Story

{numbered_essay}

---

## Entities (from A0)

{_format_entities(a0_output)}

---

Read the whole story, classify its scale, and recommend a target beat count
scaled to its length and density. List every major story sequence (in reading
order) that the beat selection must cover so none is dropped.

Provide your analysis in the structured format specified."""

    return client.generate_structured(
        prompt=user_prompt,
        response_schema=TaskK0Output,
        model=model,
        system_instruction=system_prompt,
        max_output_tokens=max_output_tokens,
        task="k0",
    )
