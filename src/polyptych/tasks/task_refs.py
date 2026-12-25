"""Reference sheets: one image per character, location and prop of the A0 cast.

Every page image is generated on its own, so nothing but the prompt and the
attached reference images keeps a character looking like the same person. The
sheets are those reference images: a three-view model sheet per character, one
establishing view per location and two views per prop, drawn in the run's style.
"""

import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from ..models import (
    Character,
    Location,
    Prop,
    ReferenceImage,
    TaskA0Output,
    TaskRefsOutput,
)
from ..style_directive import DEFAULT_COMIC_STYLE, StyleKind, build_style_block

if TYPE_CHECKING:
    from pixbridge.client import ImageClient

_SHEET_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")

_NO_TEXT = (
    "The image contains no written characters at all: no names, labels, view "
    "headings, captions or speech balloons. The sheet is reused as a reference, "
    "and any lettering on it would leak into the pages."
)


def _safe_filename(name: str) -> str:
    """Convert a subject name to a safe filename component."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _existing_sheet(refs_dir: Path, safe_name: str) -> Path | None:
    for suffix in _SHEET_SUFFIXES:
        path = refs_dir / f"ref-{safe_name}{suffix}"
        if path.exists():
            return path
    return None


def _version_existing_sheet(refs_dir: Path, safe_name: str) -> None:
    """Move an existing sheet and its prompt to the first free ``.v<N>`` slot.

    A rerun must not destroy a sheet that may already have been approved. Call
    this only once the replacement exists, so a failed generation leaves the
    current sheet untouched.
    """
    existing = _existing_sheet(refs_dir, safe_name)
    if existing is None:
        return
    n = 1
    while _existing_sheet(refs_dir, f"{safe_name}.v{n}") is not None:
        n += 1
    versioned = refs_dir / f"ref-{safe_name}.v{n}{existing.suffix}"
    existing.rename(versioned)
    prompt = refs_dir / f"ref-{safe_name}.prompt.txt"
    if prompt.exists():
        prompt.rename(refs_dir / f"ref-{safe_name}.v{n}.prompt.txt")
    print(f"[refs] Versioned prior sheet: {existing.name} -> {versioned.name}")


def _style_lines(style_prompt: str | None, kind: StyleKind) -> list[str]:
    """The style section, which leads the prompt.

    The model commits to a look early. Placed last, the style loses to the
    model-sheet scaffolding and every sheet comes out as generic concept art.
    """
    return [
        *build_style_block(style_prompt or DEFAULT_COMIC_STYLE, kind),
        "",
        "---",
        "",
    ]


def build_character_sheet_prompt(
    character: Character, style_prompt: str | None = None
) -> str:
    """Build the prompt for a three-view character reference sheet."""
    app = character.appearance
    fields = [
        ("Age", app.age_range),
        ("Height", app.height),
        ("Build", app.build),
        ("Skin tone", app.skin_tone),
        ("Face", app.face),
        ("Eyes", app.eyes),
        ("Hair", app.hair),
        ("Clothing", app.clothing),
        ("Distinguishing features", app.distinguishing_features),
    ]
    return "\n".join(
        [
            *_style_lines(style_prompt, "character_sheet"),
            "CHARACTER REFERENCE SHEET: three views of one character on a single image.",
            "",
            f"Character: {character.name}",
            f"Description: {character.description}",
            "",
            "APPEARANCE:",
            *[f"  {label}: {value}" for label, value in fields if value],
            "",
            "LAYOUT: three full-body views side by side, neutral standing pose:",
            "  1. Front view, looking straight at the viewer",
            "  2. Three-quarter view, body turned 45 degrees, looking where the body faces",
            "  3. Profile view, facing right, features and clothing fully visible",
            "",
            "REQUIREMENTS:",
            "- All three views show the same person with identical face, hair, build and clothing",
            "- Eyes open and visible, even where the description mentions a lowered or averted gaze",
            "- Line, color, shading and finish follow the STYLE in all three views",
            "- Plain, uncluttered backdrop drawn in the STYLE, so the figure reads clearly",
            "- Face and costume fully legible. Shadow over the face, a figure lost in "
            "its surroundings, or other narrative staging the style calls for belongs "
            "on the pages, not on this sheet",
            f"- {_NO_TEXT}",
        ]
    )


def build_location_sheet_prompt(
    location: Location, style_prompt: str | None = None
) -> str:
    """Build the prompt for a single establishing view of a location."""
    app = location.appearance
    return "\n".join(
        [
            *_style_lines(style_prompt, "location_sheet"),
            "LOCATION REFERENCE SHEET: a single wide establishing view.",
            "",
            f"Location: {location.name}",
            f"Description: {location.description}",
            "",
            "APPEARANCE:",
            f"  Type: {app.type}",
            f"  Atmosphere: {app.atmosphere}",
            f"  Lighting: {app.lighting}",
            f"  Key objects: {', '.join(app.key_objects) or 'none specified'}",
            f"  Spatial layout: {app.spatial_layout}",
            f"  Time of day: {app.time_of_day_default}",
            "",
            "REQUIREMENTS:",
            "- Wide angle that takes in the whole space",
            "- Every key object is visible, legible and placed as the spatial layout says",
            "- Line, color, shading and finish follow the STYLE; the picture is drawn, "
            "not a photograph, 3D render or matte painting",
            "- Keep the atmosphere of the STYLE, but lose no key object to shadow or fog",
            "- No people and no animals, except an animal listed under Key objects",
            f"- {_NO_TEXT}",
        ]
    )


def build_prop_sheet_prompt(prop: Prop, style_prompt: str | None = None) -> str:
    """Build the prompt for a two-view reference sheet of a prop."""
    return "\n".join(
        [
            *_style_lines(style_prompt, "item_sheet"),
            "PROP REFERENCE SHEET: two views of one object on a single image.",
            "",
            f"Object: {prop.name}",
            f"Appearance: {prop.appearance}",
            f"Role in the story: {prop.description}",
            "",
            "LAYOUT: two large views side by side:",
            "  1. The object lying down, seen from above at an angle",
            "  2. The same object upright, seen from the side",
            "",
            "REQUIREMENTS:",
            "- Both views show the same object with identical shape, parts, color and wear",
            "- The silhouette is unmistakable and every part of the object is visible",
            "- Plain, light, uncluttered backdrop. The object is alone: no hands, no "
            "people, no other objects",
            f"- {_NO_TEXT}",
        ]
    )


@dataclass(frozen=True)
class _Sheet:
    """One sheet to render."""

    subject_name: str
    subject_type: str
    aspect_ratio: str
    views: tuple[str, ...]
    prompt: str


def _select(kind: str, names: list[str] | None, subjects: list, filtered: bool) -> list:
    """Pick the subjects to draw: the named ones, or every non-minor one.

    When any filter is given (``filtered``), the named subjects are the complete
    set, so redrawing one location never touches the approved character sheets.
    """
    if not names:
        if filtered:
            return []
        return [s for s in subjects if getattr(s, "role", None) != "minor"]
    wanted = {n.lower() for n in names}
    unknown = sorted(wanted - {s.name.lower() for s in subjects})
    if unknown:
        print(
            f"[refs] WARNING: no {kind} named {', '.join(unknown)} "
            f"(known: {', '.join(s.name for s in subjects) or 'none'})"
        )
    return [s for s in subjects if s.name.lower() in wanted]


def _plan_sheets(
    a0_output: TaskA0Output,
    style_prompt: str | None,
    characters: list[str] | None,
    locations: list[str] | None,
    props: list[str] | None,
) -> list[_Sheet]:
    filtered = bool(characters or locations or props)
    return [
        *(
            _Sheet(
                subject_name=c.name,
                subject_type="character",
                aspect_ratio="1:1",
                views=("front", "three-quarter", "profile"),
                prompt=build_character_sheet_prompt(c, style_prompt),
            )
            for c in _select("character", characters, a0_output.characters, filtered)
        ),
        *(
            _Sheet(
                subject_name=loc.name,
                subject_type="place",
                aspect_ratio="16:9",
                views=("establishing",),
                prompt=build_location_sheet_prompt(loc, style_prompt),
            )
            for loc in _select("location", locations, a0_output.locations, filtered)
        ),
        *(
            _Sheet(
                subject_name=prop.name,
                subject_type="item",
                aspect_ratio="1:1",
                views=("lying", "upright"),
                prompt=build_prop_sheet_prompt(prop, style_prompt),
            )
            for prop in _select("prop", props, a0_output.props, filtered)
        ),
    ]


def _sheet_size(size: str | None) -> str | None:
    """Size to render a sheet at, given the page size.

    A ``WxH`` page size has the page's shape, not the sheet's, so it is dropped
    and the provider derives the pixels from the sheet's aspect ratio. A
    resolution class such as Gemini's ``2K`` carries over.
    """
    return None if size and "x" in size.lower() else size


def run_task_refs(
    a0_output: TaskA0Output,
    output_dir: Path,
    client_factory: "Callable[[], ImageClient]",
    *,
    size: str | None = None,
    quality: str | None = None,
    image_model: str | None = None,
    style_prompt: str | None = None,
    characters: list[str] | None = None,
    locations: list[str] | None = None,
    props: list[str] | None = None,
    concurrency: int = 1,
) -> TaskRefsOutput:
    """Render the reference sheets into ``<output_dir>/references/``.

    Args:
        a0_output: The cast and locations to draw.
        output_dir: The run's output directory.
        client_factory: Returns a fresh image client; called once per sheet, so
            the sheets can render in parallel.
        size: The run's page size (see :func:`_sheet_size`).
        quality: Quality level, the same as the pages'.
        image_model: Image model name.
        style_prompt: Text of the style preset.
        characters: Draw only these characters.
        locations: Draw only these locations.
        props: Draw only these props. Without any filter, everything that is not
            ``minor`` is drawn.
        concurrency: Number of sheets to render at the same time.

    Returns:
        One entry per sheet, including the failed ones.
    """
    from pixbridge.models import GenerationNotes, ImagePrompt

    refs_dir = output_dir / "references"
    refs_dir.mkdir(parents=True, exist_ok=True)

    sheets = _plan_sheets(a0_output, style_prompt, characters, locations, props)
    print(f"[refs] Rendering {len(sheets)} reference sheet(s)")

    def render(sheet: _Sheet) -> ReferenceImage:
        safe_name = _safe_filename(sheet.subject_name)
        ref = ReferenceImage(
            subject_name=sheet.subject_name,
            subject_type=sheet.subject_type,  # type: ignore[arg-type]
            views=list(sheet.views),
            generation_prompt=sheet.prompt,
        )
        try:
            image_path = client_factory().generate_image(
                prompt=ImagePrompt(
                    full_prompt=sheet.prompt,
                    generation_notes=GenerationNotes(
                        aspect_ratio=sheet.aspect_ratio, key_requirements=[]
                    ),
                ),
                output_dir=refs_dir,
                model=image_model,
                size=_sheet_size(size),
                aspect_ratio=sheet.aspect_ratio,
                quality=quality,
                usage_task="refs",
                usage_subject=f"ref-{safe_name}",
            )
            _version_existing_sheet(refs_dir, safe_name)
            output_path = refs_dir / f"ref-{safe_name}{image_path.suffix}"
            image_path.rename(output_path)
            (refs_dir / f"ref-{safe_name}.prompt.txt").write_text(
                sheet.prompt, encoding="utf-8"
            )
            ref.image_path = str(output_path)
            print(f"[refs] Saved: {output_path}")
        except Exception as e:  # noqa: BLE001 - one failed sheet must not stop the rest
            ref.failed = True
            ref.error_message = f"{type(e).__name__}: {e}"
            print(f"[refs] WARNING: {sheet.subject_name} failed: {ref.error_message}")
        return ref

    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        references = list(pool.map(render, sheets))

    failed = sum(1 for r in references if r.failed)
    print(f"[refs] Reference sheets: {len(references) - failed} done, {failed} failed")
    return TaskRefsOutput(
        references=references,
        total_requested=len(references),
        total_generated=len(references) - failed,
        total_failed=failed,
    )
