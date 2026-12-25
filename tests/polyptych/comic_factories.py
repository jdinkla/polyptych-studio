"""Factories for the cast models of the comic pipeline."""

from polyptych.models import (
    Character,
    CharacterAppearance,
    Location,
    LocationAppearance,
    TaskA0Output,
)


def make_appearance(**overrides) -> CharacterAppearance:
    defaults = dict(
        age_range="20s",
        height="average",
        build="slight build",
        skin_tone="fair",
        face="round face",
        eyes="brown eyes",
        hair="dark brown hair",
        clothing="grey coat",
        distinguishing_features="none",
    )
    defaults.update(overrides)
    return CharacterAppearance(**defaults)


def make_location_appearance(**overrides) -> LocationAppearance:
    defaults = dict(
        type="interior",
        atmosphere="dim",
        lighting="overhead lamp",
        key_objects=["desk", "chair"],
        spatial_layout="small room",
        time_of_day_default="night",
    )
    defaults.update(overrides)
    return LocationAppearance(**defaults)


# =============================================================================
# Characters & Locations
# =============================================================================


def make_character(
    name: str = "Alice",
    role: str = "protagonist",
    entity_id: str | None = None,
    **overrides,
) -> Character:
    defaults = dict(
        entity_id=entity_id,
        name=name,
        role=role,
        appearance=make_appearance(),
        first_paragraph=1,
        description=f"Test character {name}",
        appearance_phases=None,
    )
    defaults.update(overrides)
    return Character(**defaults)


def make_location(
    name: str = "Office",
    role: str = "primary",
    entity_id: str | None = None,
    **overrides,
) -> Location:
    defaults = dict(
        entity_id=entity_id,
        name=name,
        role=role,
        appearance=make_location_appearance(),
        first_paragraph=1,
        description=f"Test location {name}",
        appearance_phases=None,
    )
    defaults.update(overrides)
    return Location(**defaults)


# =============================================================================
# Task A0: Character & Location Extraction
# =============================================================================


def make_a0_output(
    characters: list[Character] | None = None,
    locations: list[Location] | None = None,
    **overrides,
) -> TaskA0Output:
    chars = characters or [make_character()]
    locs = locations or [make_location()]
    protagonist = next((c for c in chars if c.role == "protagonist"), chars[0])
    defaults = dict(
        protagonist=protagonist,
        setting_summary="A test setting",
        tone="dark",
        time_period="modern",
        characters=chars,
        locations=locs,
    )
    defaults.update(overrides)
    return TaskA0Output(**defaults)
