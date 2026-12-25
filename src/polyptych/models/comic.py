"""Pydantic models for the comic pipeline (Tasks K0 to K3, KC).

The comic pipeline turns a story into a sequence of finished comic-book
**pages**. Each page is rendered as a single image in which the model draws a
multi-panel layout *and* letters the speech balloons / captions / SFX.

The cast and locations come from ``a0`` and its reference sheets (see
``models/cast.py``). The comic-specific tasks are:

- **K0 — Beat count**: size the adaptation to the length of the story.

- **K1 — Beat selection**: read the story and pick the dramatic beats worth
  depicting, in order, each carrying the dialogue spoken during it.
- **K2 — Page & panel breakdown**: pace the selected beats into pages and
  panels — the narrative-arc layer (which beat gets a panel, which page turns
  on a reveal, where a splash earns its space).
- **K3 — Panel script & lettering**: for every panel, write the shot (the art
  description) and the lettering plan (speaker-tagged balloons, captions, SFX),
  with dialogue condensed to balloon size.
"""

from typing import Literal

from pydantic import BaseModel, Field

# =============================================================================
# Shared lettering vocabulary
# =============================================================================

BalloonKind = Literal["speech", "thought", "shout", "whisper", "caption", "off_panel"]
"""How a piece of lettering is rendered.

``speech`` ordinary balloon · ``thought`` cloud balloon · ``shout`` jagged/bold
· ``whisper`` dashed/small · ``caption`` narration box (no tail) · ``off_panel``
balloon whose speaker is outside the panel (tail points off-frame).
"""

ShotSize = Literal[
    "establishing",
    "wide",
    "full",
    "medium",
    "close_up",
    "extreme_close_up",
    "splash",
]
"""Camera distance for a panel; ``splash`` is a full-page or near-full-page panel."""


# =============================================================================
# Task K0: Beat-Count Estimation
# =============================================================================


class ComicKeySequence(BaseModel):
    """A major story movement K1 must cover, with an explicit beat budget.

    K0 enumerates these so the downstream beat selection has an explicit
    coverage checklist *and* a per-sequence allocation. This guards against two
    failure modes: whole sequences silently vanishing, and the count being
    honoured but front-loaded — the early sequences eating the budget while the
    climax/epilogue is compressed into one or two beats.
    """

    sequence: str = Field(
        ..., description="Short name of the story movement, in reading order"
    )
    importance: Literal["essential", "important", "supporting"] = Field(
        default="important",
        description="How load-bearing this sequence is for the story",
    )
    beat_budget: int = Field(
        ...,
        ge=1,
        description="How many beats this sequence should receive. Sum across all "
        "sequences should ≈ recommended_beat_count; weight by importance and the "
        "sequence's span in the source.",
    )


class TaskK0Output(BaseModel):
    """Output from Task K0: beat-count estimation for the comic pipeline.

    Sizes the adaptation to the source: a long story should yield more beats
    than a short one. ``recommended_beat_count`` becomes K1's target, and
    ``key_sequences`` is the coverage checklist K1 must satisfy.
    """

    recommended_beat_count: int = Field(
        ...,
        ge=1,
        description="Target number of beats K1 should select, scaled to the "
        "source's length and density",
    )
    reasoning: str = Field(
        ...,
        description="Why this count fits THIS story (reference its actual length, "
        "structure, and density)",
    )
    story_scale: Literal["vignette", "short_story", "novelette", "novella", "novel"] = (
        Field(..., description="Length/complexity class of the source")
    )
    key_sequences: list[ComicKeySequence] = Field(
        default_factory=list,
        description="Major story movements, in reading order, that K1 must each "
        "represent with at least one beat",
    )
    estimated_pages: int = Field(
        ...,
        ge=1,
        description="Rough finished page count at ~4-6 panels per page "
        "(informational; K2 decides the real pacing)",
    )


# =============================================================================
# Task K1: Beat Selection
# =============================================================================


class ComicDialogue(BaseModel):
    """A single line of dialogue spoken during a beat."""

    speaker: str = Field(
        ..., description="Speaking character's name as used in the source (a0)"
    )
    line: str = Field(
        ...,
        description="The spoken line, lightly trimmed but still faithful to the "
        "source. K3 condenses it further to balloon size.",
    )
    delivery: Literal["normal", "shouted", "whispered", "thought"] = Field(
        default="normal",
        description="How the line is delivered; drives the balloon kind downstream",
    )


class ComicBeat(BaseModel):
    """A dramatic beat from the story that is worth depicting as comic panels."""

    beat_number: int = Field(
        ..., description="Sequential beat number (1-indexed), in story order", ge=1
    )
    sequence_ref: int = Field(
        default=0,
        ge=0,
        description="1-indexed key_sequence (from K0) this beat belongs to; 0 when "
        "unassigned. Lets the per-sequence beat budget be honoured and audited.",
    )
    summary: str = Field(
        ..., description="One- to two-sentence summary of what happens in this beat"
    )
    visual_focus: str = Field(
        ...,
        description="The single most important thing the reader should SEE in this "
        "beat (the image hook): a gesture, an object, an expression, a reveal",
    )
    location: str = Field(
        default="",
        description="Location name where the beat occurs, referencing an a0 location "
        "(empty if unclear)",
    )
    characters: list[str] = Field(
        default_factory=list,
        description="Names of characters present in the beat, referencing a0",
    )
    dialogue: list[ComicDialogue] = Field(
        default_factory=list,
        description="Lines spoken during the beat, in order (empty for silent beats)",
    )
    dramatic_weight: Literal["minor", "normal", "key", "climax"] = Field(
        default="normal",
        description="How much page real estate this beat deserves; 'climax' beats "
        "are splash-page candidates",
    )
    paragraph_refs: list[int] = Field(
        default_factory=list,
        description="Source paragraph numbers this beat is drawn from",
    )


class TaskK1Output(BaseModel):
    """Output from Task K1: beat selection for the comic pipeline."""

    title: str = Field(..., description="Title of the work")
    logline: str = Field(..., description="One-sentence logline for the comic")
    setting_summary: str = Field(
        ..., description="Era, place, and overall mood of the world"
    )
    total_beats: int = Field(..., description="Number of beats selected", ge=1)
    beats: list[ComicBeat] = Field(
        ..., description="The selected beats in story order", min_length=1
    )


# =============================================================================
# Task K2: Page & Panel Breakdown
# =============================================================================


class ComicPanel(BaseModel):
    """A single panel within a page, mapped to one K1 beat."""

    panel_number: int = Field(
        ..., description="Panel number within the page (1-indexed, reading order)", ge=1
    )
    beat_ref: int = Field(
        ...,
        description="The K1 beat_number this panel depicts (beats may span several "
        "panels, so refs can repeat)",
        ge=1,
    )
    shot_size: ShotSize = Field(..., description="Camera distance for this panel")
    emphasis: Literal["small", "medium", "large"] = Field(
        default="medium",
        description="Relative size/weight of the panel on the page",
    )
    purpose: str = Field(
        ..., description="What this panel does for the page (establish, react, reveal…)"
    )


class ComicPage(BaseModel):
    """One comic page: a layout of panels covering a slice of the arc."""

    page_number: int = Field(..., description="Page number (1-indexed)", ge=1)
    layout: str = Field(
        ...,
        description="Human-readable layout label the renderer should follow, e.g. "
        "'3-tier 2/3/2 grid', 'splash', 'top wide + 4-panel grid'",
    )
    panel_count: int = Field(..., description="Number of panels on the page", ge=1)
    narrative_function: str = Field(
        ...,
        description="This page's role in the arc (setup, rising tension, reveal, "
        "climax, denouement…)",
    )
    page_turn_reveal: bool = Field(
        default=False,
        description="True when the final panel is a cliffhanger meant to land as the "
        "reader turns the page",
    )
    panels: list[ComicPanel] = Field(
        ..., description="Panels in reading order", min_length=1
    )


class TaskK2Output(BaseModel):
    """Output from Task K2: page & panel breakdown for the comic pipeline."""

    total_pages: int = Field(..., description="Number of pages", ge=1)
    pages: list[ComicPage] = Field(..., description="Pages in order", min_length=1)


# =============================================================================
# Task K3: Panel Script & Lettering
# =============================================================================


class ComicBalloon(BaseModel):
    """A balloon or caption to be lettered into a panel."""

    speaker: str = Field(
        default="",
        description="Speaking character's name; empty for narration/caption boxes",
    )
    kind: BalloonKind = Field(
        default="speech", description="How the balloon is rendered"
    )
    text: str = Field(
        ...,
        description="The lettered text, condensed to balloon size (aim <= 18 words)",
    )
    reading_order: int = Field(
        ...,
        description="Order the reader reads this balloon within the panel (1-indexed)",
        ge=1,
    )
    placement_hint: str = Field(
        default="",
        description="Rough placement, e.g. 'top-left', 'over the speaker', "
        "'bottom-right'",
    )


class ComicSFX(BaseModel):
    """An onomatopoeic sound effect lettered into a panel."""

    text: str = Field(..., description="The SFX lettering, e.g. 'KRAK', 'thoom'")
    placement_hint: str = Field(
        default="", description="Rough placement of the SFX in the panel"
    )


class ComicPanelScript(BaseModel):
    """The full script for one panel: the art description plus its lettering."""

    page_number: int = Field(..., description="Page this panel belongs to", ge=1)
    panel_number: int = Field(..., description="Panel number within the page", ge=1)
    beat_ref: int = Field(
        ..., description="The K1 beat_number this panel depicts", ge=1
    )
    shot_description: str = Field(
        ...,
        description="The art: camera framing, staging, character poses and "
        "expressions, key action — everything the renderer should draw. No text.",
    )
    characters: list[str] = Field(
        default_factory=list,
        description="Characters visible in the panel, referencing a0",
    )
    location: str = Field(
        default="",
        description="Location name for the panel, referencing an a0 location",
    )
    props: list[str] = Field(
        default_factory=list,
        description="Story props visible in the panel, referencing a0",
    )
    mood: str = Field(default="", description="Emotional tone of the panel")
    balloons: list[ComicBalloon] = Field(
        default_factory=list,
        description="Balloons and caption boxes in reading order (empty for silent panels)",
    )
    sfx: list[ComicSFX] = Field(
        default_factory=list, description="Sound effects lettered into the panel"
    )


class TaskK3Output(BaseModel):
    """Output from Task K3: panel scripts & lettering for the comic pipeline."""

    total_panels: int = Field(..., description="Number of panels scripted", ge=1)
    panels: list[ComicPanelScript] = Field(
        ..., description="Panel scripts in page/panel order", min_length=1
    )


# =============================================================================
# Task KC: Comprehension Critique (two-stage, asymmetric)
# =============================================================================
#
# Stage 1 (``ComicReaderReport``) is a *blind reader*: an independent LLM sees
# only the comic as a reader would (the ordered panel art + lettering), NOT the
# source. Its confusion is the signal — what a reader can't follow points at a
# real gap. Stage 2 (``TaskKcCritique``) is a *source-grounded reviewer*: it
# gets the blind reader's questions/observations PLUS the source and adjudicates
# each — genuinely missing, present-but-unclear, a reader error, or an
# acceptable omission — and routes the fix to the step that owns it (``k1`` for
# coverage, ``k3`` for clarity).


ComicGapVerdict = Literal[
    "genuinely_missing",
    "present_but_unclear",
    "reader_error",
    "acceptable_omission",
]
"""Reviewer's adjudication of a blind-reader item.

``genuinely_missing`` the story information is absent from the comic (coverage
gap → fix at K1) · ``present_but_unclear`` it is there but the script doesn't
communicate it (clarity gap → fix at K3) · ``reader_error`` the comic conveys it
fine; the reader misread · ``acceptable_omission`` intentionally cut and the
comic still works without it.
"""


class ComicReaderItem(BaseModel):
    """One thing a blind reader couldn't follow, or noticed as off."""

    kind: Literal["question", "observation"] = Field(
        ...,
        description="'question' = something the reader could not understand; "
        "'observation' = something that read as a jump, gap, or inconsistency",
    )
    text: str = Field(
        ..., description="The question or observation, in the reader's own words"
    )
    page_ref: int | None = Field(
        default=None,
        description="Page the confusion concerns, if it can be located (else null)",
    )
    panel_ref: int | None = Field(
        default=None,
        description="Panel-within-page the confusion concerns, if locatable",
    )


class ComicReaderReport(BaseModel):
    """Stage-1 output: a blind reader's understanding of the comic.

    The reader has NOT seen the source. ``understood_synopsis`` exposes
    misreadings (a wrong synopsis is itself a finding); ``items`` are the
    points a reader could not follow.
    """

    understood_synopsis: str = Field(
        ...,
        description="What the reader believes the story is about, reconstructed "
        "purely from the panels — no outside knowledge",
    )
    items: list[ComicReaderItem] = Field(
        default_factory=list,
        description="Questions and observations a reader raised while reading",
    )


class ComicCritiqueFinding(BaseModel):
    """Stage-2 output: the reviewer's verdict on one blind-reader item."""

    reader_item: str = Field(
        ..., description="The Stage-1 question/observation this verdict addresses"
    )
    verdict: ComicGapVerdict = Field(
        ..., description="Whether the gap is real, and of what kind"
    )
    source_evidence: str = Field(
        ...,
        description="Quote or paragraph reference from the source that proves the "
        "information is present or absent (the basis for the verdict)",
    )
    severity: Literal["critical", "important", "minor"] = Field(
        default="important",
        description="How much the gap hurts comprehension; only critical/important "
        "drive refinement",
    )
    target_step: Literal["k1", "k3", "none"] = Field(
        default="none",
        description="Which step fixes it: 'k1' to add/expand a beat (coverage), "
        "'k3' to rewrite the panel's art/lettering (clarity), 'none' for "
        "reader_error / acceptable_omission",
    )
    suggested_fix: str = Field(
        default="",
        description="For k1: the missing beat to add (what happens, where, who). "
        "For k3: the specific staging/caption/balloon change that would make it "
        "land. Empty when target_step is 'none'.",
    )
    page_ref: int | None = Field(
        default=None, description="Page the fix applies to, if applicable"
    )
    panel_ref: int | None = Field(
        default=None, description="Panel the fix applies to, if applicable"
    )


class TaskKcCritique(BaseModel):
    """Output from Task KC: source-grounded comprehension critique of the comic."""

    synopsis: str = Field(
        ...,
        description="The blind reader's reconstructed synopsis (carried from "
        "Stage 1) — compare against the real story to gauge how well the comic "
        "communicates",
    )
    findings: list[ComicCritiqueFinding] = Field(
        default_factory=list,
        description="Adjudicated findings, one per blind-reader item",
    )
    overall_assessment: str = Field(
        ...,
        description="One-paragraph verdict: does the comic convey the story, and "
        "what are the load-bearing gaps",
    )
    refined_panels: list[str] | None = Field(
        default=None,
        description="Panels the clarity refine rewrote AFTER this critique was "
        "adjudicated, as 'page N panel M' labels (empty list = a refine ran but "
        "changed nothing; null = no refine followed). A non-null value means this "
        "critique describes the PRE-refine script.",
    )
