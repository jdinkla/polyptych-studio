"""Comic pipeline mixin.

Turns a story into a sequence of finished comic-book **pages**. Each page is one
image in which the model draws the panels *and* letters the balloons, captions
and sound effects.

Steps: ``a0`` extracts the cast, locations and props; ``k0`` sizes the adaptation;
``refs`` draws a reference sheet for each of them; ``k1`` selects the
beats, ``k2`` paces them into pages and panels, ``k3`` writes each panel's art
and lettering; ``kc`` has the script read blind and fixes what a reader could not
follow. ``prompts`` then assembles one prompt per page in code, so the lettering
reaches the image model verbatim, and ``images`` renders the pages. ``edit`` changes
finished pages on request (see :mod:`.pipeline_comic_edit`).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import cast

from .cross_validate import comic_findings
from .image_batch import (
    BatchItem,
    BatchSettings,
    BuiltPrompt,
    ImageBatchGenerator,
    ImageFailure,
)
from .models import (
    Character,
    ComicPage,
    ComicPanelScript,
    Location,
    Prop,
    TaskA0Output,
    TaskK0Output,
    TaskK1Output,
    TaskK2Output,
    TaskK3Output,
    TaskRefsOutput,
)
from .pipeline_base import IMAGE_GEN_AVAILABLE, PipelineMixin
from .pipeline_comic_critique import ComicCritiqueMixin
from .pipeline_comic_edit import ComicEditMixin
from .pipeline_config import (
    COMIC_MODELS,
    COMIC_OUTPUT_FILES,
    COMIC_STEP_DEPENDENCIES,
    COMIC_STEPS,
    ComicStepName,
    _make_step_logger,
    comic_force_targets,
)
from .ref_utils import (
    import_external_refs,
    load_prior_cast,
    lock_cast_appearance,
    merge_refs_manifest,
    missing_subjects,
)
from .run_config import ComicRunConfig
from .style_directive import DEFAULT_COMIC_STYLE, build_style_block
from .tasks import (
    run_task_a0,
    run_task_k0,
    run_task_k1,
    run_task_k2,
    run_task_k3,
    run_task_refs,
)

# What a page image must not contain. The providers receive only the prompt text,
# so this goes into the prompt as an AVOID line.
_COMIC_NEGATIVES = [
    "watermark",
    "signature",
    "garbled text",
    "misspelled words",
    "unreadable lettering",
    "balloons covering faces",
    "page numbers",
    "panel numbers",
    "page labels",
]

# Image models tend to lay an even weave of fine strokes over skin, walls and sky.
# Naming the pattern keeps it away; a calmer style text alone does not. It works best
# as the last words of the prompt and without exceptions, so a style that is drawn in
# such a texture does not get it at all.
_SURFACE_RULES = (
    "Surface constraints: no woven, canvas or cross-hatched pattern over the page, no "
    "cellular texture, no webbing, no repeating pattern of dots or short strokes. Skin, "
    "walls and night sky are smooth, quiet painted areas."
)
_TEXTURED_STYLE = re.compile(
    r"half-?tone|ben[- ]day|screen-?tone|stippl|\b(?:cross-?|micro-)?hatch(?:ing|ed)?\b"
    r"|\bweave\b|canvas (?:tooth|texture|grain)",
    re.IGNORECASE,
)


def _surface_rules(style_block: list[str]) -> list[str]:
    """The ban on an even surface pattern, unless the style is drawn in one.

    A style that names such a texture only to rule it out misses the ban as well.
    That is the harmless mistake: the other one would strip a halftone comic of its dots.
    """
    if _TEXTURED_STYLE.search("\n".join(style_block)):
        return []
    return ["", _SURFACE_RULES]


def _supports_references(provider: str) -> bool:
    """Whether the image provider accepts reference images."""
    if not IMAGE_GEN_AVAILABLE:
        return False
    from pixbridge.providers import get_capabilities

    capabilities = get_capabilities(provider)
    return capabilities is not None and capabilities.supports_reference_images


def _character_brief(name: str, cast: dict[str, Character]) -> str:
    """Describe a character's identity in one line.

    Identity (age, build, face, hair) holds in every panel. Clothing is only the
    default: stated as a fixed trait, it makes the model draw the standing costume
    over a panel that deliberately changes it.
    """
    character = cast.get(name)
    if character is None:
        return name
    app = character.appearance
    traits = [
        app.age_range,
        app.height,
        app.build,
        f"skin: {app.skin_tone}" if app.skin_tone else "",
        app.face,
        f"eyes: {app.eyes}" if app.eyes else "",
        f"hair: {app.hair}",
        app.distinguishing_features,
    ]
    return (
        f"{name}: {'; '.join(t for t in traits if t)}. Default clothing, unless a "
        f"panel's ART says otherwise: {app.clothing}"
    )


def _location_brief(name: str, locations: dict[str, Location]) -> str:
    """Describe a location in one line."""
    location = locations.get(name)
    if location is None:
        return name
    app = location.appearance
    objects = f"; objects: {', '.join(app.key_objects)}" if app.key_objects else ""
    return (
        f"{name}: {app.type}, {app.atmosphere}; lighting: {app.lighting}; "
        f"{app.spatial_layout}{objects}"
    )


def _prop_brief(name: str, props: dict[str, Prop]) -> str:
    """Describe a prop in one line."""
    prop = props.get(name)
    return f"{name}: {prop.appearance}" if prop is not None else name


def _lettering_lines(script: ComicPanelScript) -> list[str]:
    """The panel's balloons in reading order, then its sound effects."""
    lines: list[str] = []
    for balloon in sorted(script.balloons, key=lambda b: b.reading_order):
        who = f" ({balloon.speaker})" if balloon.speaker else ""
        place = f" [{balloon.placement_hint}]" if balloon.placement_hint else ""
        kind = balloon.kind.replace("_", "-").upper()
        lines.append(f'    - {kind}{who}: "{balloon.text}"{place}')
    for sfx in script.sfx:
        place = f" [{sfx.placement_hint}]" if sfx.placement_hint else ""
        lines.append(f'    - SFX: "{sfx.text}"{place}')
    return lines


class SlidePipelineComicMixin(ComicCritiqueMixin, ComicEditMixin, PipelineMixin):
    """Mixin holding comic-pipeline methods for SlidePipeline."""

    def _load_comic_task_output(self, task_name: str) -> bool:
        """Load a comic task output from its saved YAML file."""
        return self._load_task_output_generic(
            task_name,
            output_files=COMIC_OUTPUT_FILES,
            models=COMIC_MODELS,
        )

    def _load_comic_dependencies(self, step: ComicStepName) -> None:
        """Load all required dependencies for a comic step.

        Raises:
            FileNotFoundError: If a required dependency file is missing.
        """
        self._load_dependencies_generic(
            step,
            step_deps=COMIC_STEP_DEPENDENCIES,
            output_files=COMIC_OUTPUT_FILES,
            models=COMIC_MODELS,
            pipeline_label="comic",
        )

    # -- Tasks ----------------------------------------------------------------

    def run_task_a0(self, known_cast: list[str] | None = None) -> TaskA0Output:
        """Run Task A0: Character & Location Extraction.

        ``known_cast`` lists the names used by the run whose sheets are reused,
        so that recurring subjects keep them.
        """
        log = _make_step_logger("a0")
        log("Running Task A0: Character & Location Extraction...")
        result = run_task_a0(
            source_essay=self.source_essay,
            client=self.text_client,
            model=self._model_for("a0"),
            max_output_tokens=self._max_tokens_for("a0"),
            known_cast=known_cast,
        )
        self._save_yaml(result.model_dump(), COMIC_OUTPUT_FILES["a0"])
        log(f"  Protagonist: {result.protagonist.name}")
        log(f"  Characters: {len(result.characters)}")
        log(f"  Locations: {len(result.locations)}")
        log(f"  Props: {len(result.props)}")
        return result

    def run_comic_refs(
        self,
        a0_output: TaskA0Output,
        config: ComicRunConfig,
        *,
        image_model: str | None,
        style_prompt: str | None,
        characters: list[str] | None,
        locations: list[str] | None,
        props: list[str] | None,
    ) -> TaskRefsOutput:
        """Render reference sheets and merge them into the run's manifest."""
        prior = (
            getattr(self, "task_refs_output", None)
            if self._load_comic_task_output("refs")
            else None
        )
        fresh = run_task_refs(
            a0_output=a0_output,
            output_dir=self.output_dir,
            client_factory=lambda: self._make_image_client(config.provider),
            size=config.size,
            quality=config.quality,
            image_model=image_model,
            style_prompt=style_prompt,
            characters=characters,
            locations=locations,
            props=props,
            concurrency=config.concurrency,
        )
        self.image_failures.extend(
            ImageFailure(f"reference sheet {r.subject_name}", i, r.error_message or "")
            for i, r in enumerate(fresh.references, start=1)
            if r.failed
        )
        result = merge_refs_manifest(prior, fresh)
        self.task_refs_output = result
        self._save_yaml(result.model_dump(), COMIC_OUTPUT_FILES["refs"])
        return result

    def run_task_k0(self, a0_output: TaskA0Output) -> TaskK0Output:
        """Run Task K0: Beat-Count Estimation (sizes the adaptation)."""
        log = _make_step_logger("k0")
        log("Running Task K0: Beat-Count Estimation...")
        result = run_task_k0(
            source_essay=self.source_essay,
            a0_output=a0_output,
            client=self.text_client,
            model=self._model_for("k0"),
            max_output_tokens=self._max_tokens_for("k0"),
        )
        self._save_yaml(result.model_dump(), COMIC_OUTPUT_FILES["k0"])
        log(f"  Story scale: {result.story_scale}")
        log(
            f"  Recommended beats: {result.recommended_beat_count} "
            f"(~{result.estimated_pages} pages)"
        )
        log(f"  Key sequences: {len(result.key_sequences)}")
        return result

    def run_task_k1(
        self,
        a0_output: TaskA0Output,
        target_beats: int | None = None,
        k0_output: TaskK0Output | None = None,
    ) -> TaskK1Output:
        """Run Task K1: Comic Beat Selection.

        ``target_beats`` (from K0 or a ``--target-beats`` override) sizes the
        selection; when ``None``, K1 falls back to its own scale heuristic.
        ``k0_output`` supplies the coverage checklist (key sequences) when
        available.
        """
        log = _make_step_logger("k1")
        log("Running Task K1: Comic Beat Selection...")
        if target_beats is not None:
            log(f"  Target beats: {target_beats}")
        key_sequences = k0_output.key_sequences if k0_output else None
        result = run_task_k1(
            source_essay=self.source_essay,
            a0_output=a0_output,
            client=self.text_client,
            model=self._model_for("k1"),
            max_output_tokens=self._max_tokens_for("k1"),
            target_beats=target_beats,
            key_sequences=key_sequences,
        )
        self._save_yaml(result.model_dump(), COMIC_OUTPUT_FILES["k1"])
        log(f"  Title: {result.title}")
        log(f"  Beats selected: {result.total_beats}")
        return result

    def run_task_k2(self, k1_output: TaskK1Output) -> TaskK2Output:
        """Run Task K2: Comic Page & Panel Breakdown."""
        log = _make_step_logger("k2")
        log("Running Task K2: Page & Panel Breakdown...")
        result = run_task_k2(
            k1_output=k1_output,
            client=self.text_client,
            model=self._model_for("k2"),
            max_output_tokens=self._max_tokens_for("k2"),
        )
        self._save_yaml(result.model_dump(), COMIC_OUTPUT_FILES["k2"])
        total_panels = sum(p.panel_count for p in result.pages)
        log(f"  Pages: {result.total_pages} | Panels: {total_panels}")
        return result

    def run_task_k3(
        self,
        k1_output: TaskK1Output,
        k2_output: TaskK2Output,
        a0_output: TaskA0Output,
    ) -> TaskK3Output:
        """Run Task K3: Comic Panel Script & Lettering."""
        log = _make_step_logger("k3")
        log("Running Task K3: Panel Script & Lettering...")
        result = run_task_k3(
            k1_output=k1_output,
            k2_output=k2_output,
            a0_output=a0_output,
            client=self.text_client,
            model=self._model_for("k3"),
            max_output_tokens=self._max_tokens_for("k3"),
        )
        self._save_yaml(result.model_dump(), COMIC_OUTPUT_FILES["k3"])
        log(f"  Panels scripted: {result.total_panels}")
        return result

    # -- Page prompts ---------------------------------------------------------

    def _page_references(
        self,
        characters: list[str],
        props: list[str],
        locations: list[str],
        refs_output: TaskRefsOutput | None,
    ) -> list[tuple[str, str]]:
        """The images to attach to a page, as (what it shows, path) pairs.

        The sheets of the page's characters come first, then its props and
        locations (providers that cap the number of references drop the last
        ones), then the run's own reference images (``--ref-image`` and a style exemplar).
        Those have to be listed here: the image client applies its default
        references only to calls that bring none of their own.
        """
        references: list[tuple[str, str]] = []
        if refs_output is not None:
            sheets: dict[tuple[str, str], str] = {}
            for ref in refs_output.references:
                if ref.failed or not ref.image_path:
                    continue
                # The recorded path depends on the working directory of the run that
                # drew the sheet, so look in this output directory first.
                recorded = Path(ref.image_path)
                for path in (self.output_dir / "references" / recorded.name, recorded):
                    if path.exists():
                        sheets[(ref.subject_type, ref.subject_name.lower())] = str(path)
                        break
            for kind, what, names in (
                ("character", "character sheet of", characters),
                ("item", "views of the prop", props),
                ("place", "view of the location", locations),
            ):
                for name in names:
                    sheet = sheets.get((kind, name.lower()))
                    if sheet:
                        references.append((f"{what} {name}", sheet))
        references.extend(
            ("general style reference", str(p)) for p in self._image_ref_paths
        )
        return references

    def _build_page_prompt(
        self,
        page: ComicPage,
        scripts: dict[tuple[int, int], ComicPanelScript],
        k1_output: TaskK1Output,
        a0_output: TaskA0Output,
        style_prompt: str | None,
        refs_output: TaskRefsOutput | None,
    ) -> dict:
        """Assemble the prompt data for one page."""
        cast = {c.name: c for c in a0_output.characters}
        places = {loc.name: loc for loc in a0_output.locations}
        prop_looks = {p.name: p for p in a0_output.props}
        beats = {b.beat_number: b for b in k1_output.beats}
        characters: list[str] = []
        props: list[str] = []
        locations: list[str] = []

        panels: list[str] = []
        for panel in page.panels:
            script = scripts.get((page.page_number, panel.panel_number))
            panels.append(
                f"[Panel {panel.panel_number} | {panel.shot_size.replace('_', ' ')} | "
                f"{panel.emphasis}]"
            )
            if script is None:
                beat = beats.get(panel.beat_ref)
                if beat is not None:
                    panels.append(f"  ART: {beat.visual_focus}. {beat.summary}")
                panels.append("")
                continue
            panels.append(f"  ART: {script.shot_description}")
            if script.location:
                panels.append(f"  PLACE: {script.location}")
                if script.location not in locations:
                    locations.append(script.location)
            if script.mood:
                panels.append(f"  MOOD: {script.mood}")
            characters.extend(c for c in script.characters if c not in characters)
            props.extend(p for p in script.props if p not in props)
            lettering = _lettering_lines(script)
            if lettering:
                panels.append("  LETTERING:")
                panels.extend(lettering)
            else:
                panels.append("  LETTERING: none, this panel is silent")
            panels.append("")

        references = self._page_references(characters, props, locations, refs_output)

        # The style leads, for the reason given in tasks/task_refs.py.
        style_block = build_style_block(
            style_prompt or DEFAULT_COMIC_STYLE, "comic_page"
        )
        parts = [
            *style_block,
            "",
            "---",
            "",
            # No "page N of M": image models letter such strings into the art.
            f"GOAL: One finished comic-book page. {page.narrative_function}",
            "",
        ]
        if references:
            parts.append("REFERENCE IMAGES (attached in this order):")
            parts.extend(
                f"  - Image {i}: {what}" for i, (what, _) in enumerate(references, 1)
            )
            parts.append(
                "Take faces, hair, build, costume, objects, places and drawing style "
                "from them. Draw the figures in the poses the panels ask for; do not "
                "copy a sheet's side-by-side views or its empty backdrop."
            )
            parts.append("")
        parts.extend(
            [
                f"PAGE LAYOUT: {page.layout}. Exactly {page.panel_count} panel(s), "
                "clearly separated, read left to right and top to bottom. Panel "
                "borders and gutters follow the STYLE.",
                "",
                "PANELS:",
                *panels,
            ]
        )
        if characters:
            parts.append(
                "CHARACTERS (the same person in every panel; a panel's ART decides "
                "clothing, pose and physical condition):"
            )
            parts.extend(f"  - {_character_brief(c, cast)}" for c in characters)
            parts.append("")
        if props:
            parts.append(
                "PROPS (the same object in every panel, with the same shape and "
                "parts; it stays recognizable when someone holds it):"
            )
            parts.extend(f"  - {_prop_brief(p, prop_looks)}" for p in props)
            parts.append("")
        if locations:
            parts.append(
                "PLACES (a panel's ART decides the time of day and what has changed):"
            )
            parts.extend(f"  - {_location_brief(loc, places)}" for loc in locations)
            parts.append("")
        parts.extend(
            [
                "LETTERING RULES: Letter every quoted text once, word for word, in "
                "the panel that lists it. The name in brackets is the speaker: the "
                "balloon's single tail points at that character, and the name itself is "
                "not lettered. SPEECH is an ordinary balloon, THOUGHT a cloud, SHOUT "
                "a jagged balloon with bold letters, WHISPER a dashed outline with "
                "small letters, CAPTION a box without a tail, OFF-PANEL a balloon "
                "whose tail points out of the panel, SFX large drawn letters. "
                "Placement notes in square brackets are instructions, not text. "
                "Balloons are large enough to read and leave faces uncovered. The "
                "page carries no other writing.",
                "",
                "AVOID: " + ", ".join(_COMIC_NEGATIVES) + ".",
                *_surface_rules(style_block),
            ]
        )
        return {
            "page_number": page.page_number,
            "layout": page.layout,
            "characters_in_frame": characters,
            "props": props,
            "locations": locations,
            "reference_images": [path for _, path in references],
            "full_prompt": "\n".join(parts),
        }

    def _build_comic_page_prompts(
        self,
        k1_output: TaskK1Output,
        k2_output: TaskK2Output,
        k3_output: TaskK3Output,
        a0_output: TaskA0Output,
        style_prompt: str | None,
        refs_output: TaskRefsOutput | None = None,
    ) -> list[dict]:
        """Assemble and save one image prompt per page (no LLM call)."""
        log = _make_step_logger("prompts")
        log("Assembling comic page prompts...")
        for finding in comic_findings(
            a0=a0_output, k1=k1_output, k2=k2_output, k3=k3_output
        ):
            log(f"  {finding.severity.upper()}: {finding.message}")

        scripts = {(p.page_number, p.panel_number): p for p in k3_output.panels}
        page_prompts: list[dict] = []
        for page in k2_output.pages:
            prompt_data = self._build_page_prompt(
                page, scripts, k1_output, a0_output, style_prompt, refs_output
            )
            page_prompts.append(prompt_data)
            self._save_yaml(
                prompt_data, f"prompts/page-{page.page_number:03d}-prompt.yaml"
            )
        log(f"  Page prompts assembled: {len(page_prompts)}")
        return page_prompts

    # -- Images ---------------------------------------------------------------

    def _finish_page_prompt(
        self, item_id: str, full_prompt: str, reference_images: list[Path]
    ) -> tuple[str, list[Path]]:
        """Last change to a page's prompt and references before it is rendered.

        Does nothing here. An extension overrides it to add its own guidance, for
        example a composition sketch per page.
        """
        del item_id
        return full_prompt, reference_images

    def _run_comic_images(
        self,
        page_prompts: list[dict],
        config: ComicRunConfig,
        *,
        image_model: str | None,
        force: bool = False,
    ) -> None:
        """Render one image per page, ``config.concurrency`` pages at a time."""
        if not IMAGE_GEN_AVAILABLE:
            print("[images] Image generation not available (missing pixbridge package)")
            return

        from pixbridge.models import GenerationNotes, ImagePrompt

        def build(prompt_data: dict) -> BuiltPrompt:
            full_prompt, references = self._finish_page_prompt(
                f"page-{prompt_data['page_number']:03d}",
                prompt_data["full_prompt"],
                [Path(p) for p in prompt_data["reference_images"]],
            )
            return BuiltPrompt(
                ImagePrompt(
                    full_prompt=full_prompt,
                    generation_notes=GenerationNotes(
                        aspect_ratio=config.aspect_ratio, key_requirements=[]
                    ),
                ),
                ref_paths=references,
            )

        batch = ImageBatchGenerator(
            client_factory=lambda: self._make_image_client(config.provider),
            failure_sink=self.image_failures,
            images_dir=self.output_dir / "images",
            label="page",
            build_prompt=build,
            settings=BatchSettings(
                size=config.size,
                aspect_ratio=config.aspect_ratio,
                quality=config.quality,
                image_model=image_model,
            ),
        )
        items = [
            BatchItem(
                index=p["page_number"],
                item_id=f"page-{p['page_number']:03d}",
                payload=p,
            )
            for p in page_prompts
        ]
        if config.concurrency <= 1:
            batch.report(batch.run_sequential(items, skip_existing=not force))
            return
        work_items, skipped = batch.build_preloaded_work_items(items, force=force)
        if batch.log_resume(work_items, skipped):
            batch.run_concurrent(work_items, num_consumers=config.concurrency)

    # -- Orchestration --------------------------------------------------------

    def run_comic_pipeline(self, config: ComicRunConfig) -> Path:
        """Run the full comic pipeline to generate finished comic-book pages."""
        image_model = config.image_model or self._image_model_for(config.provider)

        self._set_image_run_defaults(
            ref_images=config.ref_images,
            output_format=config.output_format,
            output_compression=config.output_compression,
        )

        if config.from_step not in COMIC_STEPS:
            raise ValueError(
                f"Invalid from_step: {config.from_step}. Valid steps: {', '.join(COMIC_STEPS)}"
            )
        if config.to_step not in COMIC_STEPS:
            raise ValueError(
                f"Invalid to_step: {config.to_step}. Valid steps: {', '.join(COMIC_STEPS)}"
            )

        start_index = COMIC_STEPS.index(config.from_step)
        end_index = COMIC_STEPS.index(config.to_step)
        if start_index > end_index:
            raise ValueError(
                f"--from {config.from_step} is after --to {config.to_step}. "
                f"Step order: {', '.join(COMIC_STEPS)}"
            )

        if config.page_edits and not _supports_references(config.provider):
            raise ValueError(
                f"{config.provider} does not accept images as input, so it cannot "
                "edit pages. Choose another provider with --provider."
            )

        print("Running Comic Pipeline")
        print(f"  Source: {self.source_path}")
        print(f"  Output: {self.output_dir}")
        if config.from_step != "a0":
            print(f"  Starting from: {config.from_step}")
        if config.to_step not in ("images", "edit"):
            print(f"  Stopping after: {config.to_step}")
        if config.skip_refs:
            print("  Reference sheets: skipped")
        print()

        if config.from_step == "edit":
            # Needs nothing but the pages. The manifest keeps describing the run
            # that drew them; page-edits.yaml records the edits.
            self.run_comic_edits(config, image_model=image_model)
            return self.output_dir

        style_prompt = None
        if config.style_prompt_path:
            style_path = Path(config.style_prompt_path)
            if not style_path.exists():
                raise FileNotFoundError(
                    f"Style prompt file not found: {config.style_prompt_path}"
                )
            style_prompt = style_path.read_text()
            print(f"Loaded style prompt from: {config.style_prompt_path}")

        if start_index > 0:
            self._load_comic_dependencies(cast(ComicStepName, config.from_step))
            print("Loaded existing outputs for dependencies")
            print()

        # Initialize outputs from any previously-loaded state.
        task_a0_output: TaskA0Output | None = getattr(self, "task_a0_output", None)
        task_refs_output: TaskRefsOutput | None = getattr(
            self, "task_refs_output", None
        )
        task_k0_output: TaskK0Output | None = getattr(self, "task_k0_output", None)
        task_k1_output: TaskK1Output | None = getattr(self, "task_k1_output", None)
        task_k2_output: TaskK2Output | None = getattr(self, "task_k2_output", None)
        task_k3_output: TaskK3Output | None = getattr(self, "task_k3_output", None)

        def in_range(step: str) -> bool:
            return start_index <= COMIC_STEPS.index(step) <= end_index

        # ``--force`` regenerates the resume step and everything that depends on
        # it, NOT every in-range step. The comic DAG has two independent branches
        # off a0 (refs vs. the k1→k2→k3 script chain), so ``--from refs --force``
        # rebuilds the reference sheets without re-running the costly k1/k2/k3 LLM
        # tasks they don't feed. With no ``--force`` the set is empty and every
        # in-range step falls through to reuse-if-present.
        force_targets = (
            comic_force_targets(config.from_step) if config.force else frozenset()
        )

        def reuse_existing(step: str) -> bool:
            """For an in-range step, reuse a valid existing output instead of
            regenerating it. Returns True (and loads the output onto self) when
            an existing output was found and reused; False when the step must
            run. A step in ``force_targets`` always regenerates. This keeps a
            resumed run (e.g. ``--from refs``) from clobbering already-generated
            k1/k2/k3 outputs, mirroring the image step's skip-existing behaviour."""
            if step in force_targets:
                return False
            if self._load_comic_task_output(step):
                print(
                    f"  [{step}] reusing existing output (pass --force to regenerate)"
                )
                print()
                return True
            return False

        # A0: Character & Location Extraction. k2 does not depend on it, so a run
        # resumed there loads it if it exists.
        prior_cast = load_prior_cast(config.refs_from) if config.refs_from else None
        if in_range("a0"):
            if reuse_existing("a0"):
                task_a0_output = getattr(self, "task_a0_output", None)
            else:
                # The reused sheets are found by name, and A0 makes up a label for
                # every unnamed character, so it is given the names used before.
                known_cast = (
                    [
                        s.name
                        for s in (
                            *prior_cast.characters,
                            *prior_cast.locations,
                            *prior_cast.props,
                        )
                    ]
                    if prior_cast is not None
                    else None
                )
                task_a0_output = self.run_task_a0(known_cast=known_cast)
                print()
        elif task_a0_output is None and self._load_comic_task_output("a0"):
            task_a0_output = getattr(self, "task_a0_output", None)

        if prior_cast is not None and task_a0_output is not None:
            matched = lock_cast_appearance(task_a0_output, prior_cast)
            if matched:
                self._save_yaml(task_a0_output.model_dump(), COMIC_OUTPUT_FILES["a0"])
                print(f"[a0] Appearance taken from --refs-from: {', '.join(matched)}")
                print()

        # K0: Beat-Count Estimation. Sizes K1's selection. A --target-beats
        # override (config.target_beats) wins and skips estimation. The
        # resolved target is threaded into K1 below; when it cannot be determined K1 falls back to its own scale
        # heuristic, so older output dirs without a k0 file still resume.
        target_beats: int | None = config.target_beats
        if in_range("k0"):
            if target_beats is not None:
                print(f"  [k0] target beats overridden: {target_beats}")
                print()
            elif reuse_existing("k0"):
                task_k0_output = getattr(self, "task_k0_output", None)
                if task_k0_output is not None:
                    target_beats = task_k0_output.recommended_beat_count
            else:
                assert task_a0_output is not None
                task_k0_output = self.run_task_k0(a0_output=task_a0_output)
                target_beats = task_k0_output.recommended_beat_count
                print()

        # Resuming after k0 without an override: recover the count from a saved
        # k0 output, or fall back to an existing k1's beat count.
        if target_beats is None and start_index > COMIC_STEPS.index("k0"):
            if self._load_comic_task_output("k0"):
                task_k0_output = getattr(self, "task_k0_output", None)
                if task_k0_output is not None:
                    target_beats = task_k0_output.recommended_beat_count
                    print(f"Using beat count from existing K0 output: {target_beats}")
            elif task_k1_output is not None:
                target_beats = task_k1_output.total_beats

        # Refs: reference sheets, drawn from a0. Without --force, existing sheets
        # are kept and only missing or failed ones are drawn, also when the run
        # resumes at a later step; naming subjects redraws exactly those.
        redraw_refs = "refs" in force_targets
        if self._load_comic_task_output("refs"):
            task_refs_output = getattr(self, "task_refs_output", None)
        if config.refs_from and (task_refs_output is None or redraw_refs):
            task_refs_output = import_external_refs(config.refs_from, self.output_dir)
            self._save_yaml(task_refs_output.model_dump(), COMIC_OUTPUT_FILES["refs"])
            redraw_refs = False
            print(
                f"[refs] Copied {task_refs_output.total_generated} reference sheet(s) "
                f"from {config.refs_from}"
            )
            print()
        if config.skip_refs or end_index < COMIC_STEPS.index("refs"):
            pass
        elif not _supports_references(config.provider):
            print(
                f"[refs] Skipped: {config.provider} does not accept reference images. "
                "The characters are described in the page prompts only."
            )
            print()
        else:
            assert task_a0_output is not None
            wanted = {
                "characters": config.ref_characters,
                "locations": config.ref_locations,
                "props": config.ref_props,
            }
            named = in_range("refs") and any(wanted.values())
            if not named and not redraw_refs and task_refs_output is not None:
                wanted = missing_subjects(task_a0_output, task_refs_output)
            if named or redraw_refs or task_refs_output is None or any(wanted.values()):
                task_refs_output = self.run_comic_refs(
                    task_a0_output,
                    config,
                    image_model=image_model,
                    style_prompt=style_prompt,
                    **wanted,
                )
                print()
            elif in_range("refs"):
                print("  [refs] reusing existing output (pass --force to redraw)")
                print()
        sheets_failed = bool(self.image_failures)

        # K1: Beat Selection.
        if in_range("k1"):
            if reuse_existing("k1"):
                task_k1_output = getattr(self, "task_k1_output", None)
            else:
                assert task_a0_output is not None
                task_k1_output = self.run_task_k1(
                    a0_output=task_a0_output,
                    target_beats=target_beats,
                    k0_output=task_k0_output,
                )
                print()

        # K2: Page & Panel Breakdown.
        if in_range("k2"):
            if reuse_existing("k2"):
                task_k2_output = getattr(self, "task_k2_output", None)
            else:
                assert task_k1_output is not None
                task_k2_output = self.run_task_k2(k1_output=task_k1_output)
                print()

        # K3: Panel Script & Lettering.
        if in_range("k3"):
            if reuse_existing("k3"):
                task_k3_output = getattr(self, "task_k3_output", None)
            else:
                assert (
                    task_a0_output is not None
                    and task_k1_output is not None
                    and task_k2_output is not None
                )
                task_k3_output = self.run_task_k3(
                    k1_output=task_k1_output,
                    k2_output=task_k2_output,
                    a0_output=task_a0_output,
                )
                print()

        # KC: Comprehension critique (blind read -> source-grounded review) with
        # routed refine. Clarity gaps rewrite k3 in place; with
        # --critique-recover-coverage, coverage gaps re-run k1->k2->k3. The
        # (possibly refined) outputs flow into the page prompts below, so they are
        # reassigned here. Skipped entirely with --skip-critique.
        if in_range("kc"):
            if not config.skip_critique and reuse_existing("kc"):
                # Already critiqued in a prior run; the refined k1/k2/k3 outputs
                # were saved through and are already loaded.
                pass
            else:
                assert (
                    task_a0_output is not None
                    and task_k1_output is not None
                    and task_k2_output is not None
                    and task_k3_output is not None
                )
                (
                    task_k1_output,
                    task_k2_output,
                    task_k3_output,
                    _kc_critique,
                ) = self.run_comic_critique(
                    k1_output=task_k1_output,
                    k2_output=task_k2_output,
                    k3_output=task_k3_output,
                    a0_output=task_a0_output,
                    k0_output=task_k0_output,
                    target_beats=target_beats,
                    skip_critique=config.skip_critique,
                    critique_rounds=config.critique_rounds,
                    recover_coverage=config.critique_recover_coverage,
                )
                print()

        # Prompts: deterministic page-prompt assembly (free). Also build them
        # when an images-only run needs them.
        page_prompts: list[dict] = []
        build_prompts = in_range("prompts") or (
            not config.skip_images and in_range("images")
        )
        if build_prompts:
            assert (
                task_a0_output is not None
                and task_k1_output is not None
                and task_k2_output is not None
                and task_k3_output is not None
            )
            page_prompts = self._build_comic_page_prompts(
                k1_output=task_k1_output,
                k2_output=task_k2_output,
                k3_output=task_k3_output,
                a0_output=task_a0_output,
                style_prompt=style_prompt,
                refs_output=(
                    task_refs_output if _supports_references(config.provider) else None
                ),
            )
            print()

        # Images: one per page. Re-render only when the images step is itself a
        # force target — forcing an upstream *identity* step (refs) leaves the
        # existing pages in place (see comic_force_targets).
        if not config.skip_images and in_range("images") and page_prompts:
            if sheets_failed:
                # Pages drawn without a sheet would have to be paid for again.
                print(
                    "[images] Pages not rendered: some reference sheets failed. "
                    "Re-run to retry them, or pass --skip-refs to go on without."
                )
            else:
                self._run_comic_images(
                    page_prompts,
                    config,
                    image_model=image_model,
                    force="images" in force_targets,
                )

        self._write_manifest("comic", config)

        if config.page_edits and in_range("edit"):
            if self.image_failures:
                print("[edit] Skipped: some images failed. Repeat --edit afterwards.")
            else:
                self.run_comic_edits(config, image_model=image_model)

        print()
        print("Comic pipeline complete!")
        print(f"Output directory: {self.output_dir}")

        return self.output_dir
