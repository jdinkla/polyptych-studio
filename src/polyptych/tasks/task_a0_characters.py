"""Task A0: Character & Location Extraction."""

from ..client import TextClient
from ..models import TaskA0Output
from ..prompt_loader import load_comic_task_prompt
from ..text_utils import number_paragraphs


def run_task_a0(
    source_essay: str,
    client: TextClient,
    model: str,
    max_output_tokens: int | None = None,
    known_cast: list[str] | None = None,
) -> TaskA0Output:
    """Run Task A0: Character & Location Extraction.

    Extracts the protagonist, the other significant characters and the locations
    of a story, each with a concrete appearance to draw from.

    Args:
        source_essay: The source fiction text.
        client: Text client for generation.
        model: The model to use for generation.
        known_cast: Canonical subject names from a prior run's reference sheets
            (``--refs-from``). A0 invents a label for each unnamed subject, so two
            independent extractions of the same text diverge ("The Detective" vs.
            "The Investigator"); since every downstream reuse mechanism is keyed on
            ``name.lower()``, that divergence breaks the join. Seeding these names
            into the prompt makes A0 reuse them verbatim for recurring subjects so
            the reuse actually matches.

    Returns:
        TaskA0Output with character data and metadata.
    """
    system_prompt = load_comic_task_prompt("a0")
    numbered_essay = number_paragraphs(source_essay)

    known_cast_block = ""
    if known_cast:
        names = "\n".join(f"- {name}" for name in known_cast)
        known_cast_block = f"""
## Known Recurring Cast — reuse these EXACT names

This adaptation reuses character and location reference sheets from a prior run. For any
subject below that also appears in this text, use the **exact** name shown — do not coin a
new label (e.g. do not rename "The Detective" to "The Investigator", or "The Detective's
Office" to "The Investigator's Office"). Coin fresh names only for subjects NOT in this list.

{names}

---
"""

    user_prompt = f"""Extract the characters, locations and props of the following story.

## Source Text

{numbered_essay}

---
{known_cast_block}

Extract characters following the methodology in the system instructions:

1. Identify the protagonist and all significant characters
2. Describe the physical appearance of each in detail
3. List the locations where scenes take place, with their objects and layout
4. List the props, if the story turns on any object
5. Summarize the settings, the time period and the tone

Output them in the structured format specified."""

    result = client.generate_structured(
        prompt=user_prompt,
        response_schema=TaskA0Output,
        model=model,
        system_instruction=system_prompt,
        max_output_tokens=max_output_tokens,
        task="a0",
    )

    return result
