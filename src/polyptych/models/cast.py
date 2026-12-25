"""Pydantic models for a story's cast, its locations and their reference sheets.

``a0`` extracts who and what appears in a story; ``refs`` renders one reference
sheet per character and location, which later image steps attach to hold the
identity of each subject. The comic pipeline uses both. They are kept apart from
the comic models because nothing in them is specific to comics.
"""

from typing import Literal

from pydantic import (
    BaseModel,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

# =============================================================================
# Task A0: Cast & Location Extraction
# =============================================================================


class CharacterAppearance(BaseModel):
    """Physical appearance description for a character."""

    age_range: str = Field(..., description="Approximate age range")
    height: str = Field(
        default="average",
        description="Height (e.g., 'tall, ~180cm', 'petite, barely 150cm', 'average')",
    )
    build: str = Field(..., description="Body type and build")
    skin_tone: str = Field(
        default="fair",
        description="Skin complexion (e.g., 'pale porcelain', 'warm olive', 'dark brown')",
    )
    face: str = Field(
        default="",
        description="Face shape and key facial features (e.g., 'sharp cheekbones, narrow chin, thin lips')",
    )
    eyes: str = Field(
        default="",
        description="Eye color, shape, expression quality (e.g., 'large dark brown eyes, slightly downturned, melancholic')",
    )
    hair: str = Field(..., description="Hair color, style, length")
    clothing: str = Field(
        ...,
        description="Clothing with colors and materials (e.g., 'faded grey cotton day dress, high-necked, patched at the elbows')",
    )
    distinguishing_features: str = Field(
        ..., description="Scars, accessories, habitual gestures, notable features"
    )


class AppearancePhase(BaseModel):
    """A time-bounded appearance for a character whose look changes."""

    phase_name: str = Field(..., description="Short label, e.g. 'aged Mathilde'")
    from_paragraph: int = Field(
        ..., description="Paragraph where this phase begins (inclusive)"
    )
    to_paragraph: int | None = Field(
        default=None, description="Last paragraph (inclusive). None = to end of story."
    )
    appearance: CharacterAppearance = Field(
        ..., description="Full appearance for this phase"
    )
    change_description: str = Field(..., description="What changed and why")


class Character(BaseModel):
    """A character extracted from fiction."""

    entity_id: str | None = Field(
        default=None, description="Unique entity ID (e.g. CH01, CH02)"
    )
    name: str = Field(..., description="Character name")
    role: Literal[
        "protagonist", "deuteragonist", "antagonist", "supporting", "minor"
    ] = Field(..., description="Character role in the story")
    appearance: CharacterAppearance = Field(..., description="Physical appearance")
    first_paragraph: int = Field(
        ..., description="Paragraph where character first appears"
    )
    description: str = Field(
        ..., description="Brief character description and personality"
    )
    appearance_phases: list[AppearancePhase] | None = Field(
        default=None,
        description="Appearance phases for characters who visibly change. "
        "The main 'appearance' field is the initial/default look.",
    )


class LocationAppearance(BaseModel):
    """Physical appearance description for a location."""

    type: Literal["interior", "exterior", "hybrid"] = Field(
        ..., description="Interior, exterior, or hybrid space"
    )
    atmosphere: str = Field(
        ..., description="Atmosphere (e.g., 'dim, cluttered, smoke-filled')"
    )
    lighting: str = Field(
        ..., description="Lighting (e.g., 'single desk lamp, harsh shadows')"
    )
    key_objects: list[str] = Field(
        ..., description="Persistent objects (e.g., 'cracked window', 'rotary phone')"
    )
    spatial_layout: str = Field(
        ...,
        description="Spatial layout (e.g., 'small office, desk facing door, window behind')",
    )
    time_of_day_default: str = Field(
        ..., description="Default time of day (e.g., 'night')"
    )


class LocationAppearancePhase(BaseModel):
    """A time-bounded appearance for a location whose look changes."""

    phase_name: str = Field(..., description="Short label, e.g. 'pantomime stage'")
    from_paragraph: int = Field(
        ..., description="Paragraph where this phase begins (inclusive)"
    )
    to_paragraph: int | None = Field(
        default=None, description="Last paragraph (inclusive). None = to end of story."
    )
    appearance: LocationAppearance = Field(
        ..., description="Full appearance for this phase"
    )
    change_description: str = Field(..., description="What changed and why")


class Location(BaseModel):
    """A location extracted from fiction."""

    entity_id: str | None = Field(
        default=None, description="Unique entity ID (e.g. LOC01, LOC02)"
    )
    name: str = Field(..., description="Location name")
    role: Literal["primary", "secondary", "minor"] = Field(
        ..., description="Location role in the story"
    )
    appearance: LocationAppearance = Field(..., description="Physical appearance")
    first_paragraph: int = Field(
        ..., description="Paragraph where location first appears"
    )
    description: str = Field(..., description="Brief location description")
    appearance_phases: list[LocationAppearancePhase] | None = Field(
        default=None,
        description="Appearance phases for locations that visibly change. "
        "The main 'appearance' field is the initial/default look.",
    )


class Prop(BaseModel):
    """An object the story turns on, which has to look the same every time."""

    name: str = Field(..., description="Short name (e.g. 'the silver locket')")
    appearance: str = Field(
        ...,
        description="Size, shape, material, color and wear, concrete enough to draw",
    )
    first_paragraph: int = Field(..., description="Paragraph where it first appears")
    description: str = Field(..., description="Its part in the story")


class TaskA0Output(BaseModel):
    """Output from Task A0: Character & Location Extraction."""

    protagonist: Character = Field(..., description="The main character")
    characters: list[Character] = Field(..., description="All significant characters")
    locations: list[Location] = Field(
        default_factory=list, description="Significant locations in the story"
    )
    props: list[Prop] = Field(
        default_factory=list,
        description="The few objects the story turns on (often none)",
    )
    setting_summary: str = Field(
        ..., max_length=1000, description="Summary of primary settings"
    )
    time_period: str = Field(
        ..., max_length=100, description="Time period / era of the story"
    )
    tone: str = Field(..., max_length=2000, description="Overall tone of the fiction")

    @field_validator("tone", "setting_summary", mode="before")
    @classmethod
    def truncate_overlong_strings(cls, v: str, info: ValidationInfo) -> str:
        """Truncate strings that exceed their field limit (e.g. from repaired JSON)."""
        limit = 2000 if info.field_name == "tone" else 1000
        return v[:limit] if isinstance(v, str) else v

    @model_validator(mode="after")
    def deduplicate_protagonist_from_characters(self) -> "TaskA0Output":
        """Ensure the protagonist appears in characters exactly once, then auto-assign entity IDs."""
        proto_name = self.protagonist.name.lower()
        deduped = [c for c in self.characters if c.name.lower() != proto_name]
        self.characters = [self.protagonist] + deduped
        # Auto-assign character entity IDs where missing
        for i, char in enumerate(self.characters, start=1):
            if char.entity_id is None:
                char.entity_id = f"CH{i:02d}"
        # Keep protagonist in sync (it's the same object as characters[0])
        self.protagonist = self.characters[0]
        # Auto-assign location entity IDs where missing
        for i, loc in enumerate(self.locations, start=1):
            if loc.entity_id is None:
                loc.entity_id = f"LOC{i:02d}"
        return self


# =============================================================================
# Refs: Reference Sheets
# =============================================================================


class ReferenceImage(BaseModel):
    """A generated reference sheet for a character, place, or item."""

    subject_name: str = Field(..., description="Name of the subject")
    subject_type: Literal["character", "place", "item"] = Field(
        ..., description="Type of subject"
    )
    state_name: str | None = Field(
        default=None,
        description="Visual state this sheet depicts (e.g. 'nightgown', "
        "'defended'), or None for the subject's default state",
    )
    image_path: str | None = Field(
        default=None, description="Path to the generated reference image"
    )
    views: list[str] = Field(
        default_factory=lambda: ["front", "three-quarter", "profile"],
        description="Views included in the reference sheet",
    )
    generation_prompt: str = Field(
        default="", description="Prompt used to generate the reference"
    )
    failed: bool = Field(
        default=False, description="Whether generation failed for this subject"
    )
    error_message: str | None = Field(
        default=None, description="Error message if generation failed"
    )


class TaskRefsOutput(BaseModel):
    """Output from Task Refs: Reference Sheet Generation."""

    references: list[ReferenceImage] = Field(
        ..., description="Generated reference images"
    )
    total_requested: int = Field(..., description="Number of references requested")
    total_generated: int = Field(..., description="Number successfully generated")
    total_failed: int = Field(default=0, description="Number that failed to generate")
