"""Editing finished comic pages (step ``edit``).

A page with one local mistake is better edited than redrawn: a redraw changes the
whole page and can break what was right. The step sends the finished page to the
image model together with an instruction. The old page is moved to
``page-history/`` once its edit has succeeded, and ``page-edits.yaml`` records
what was asked for.
"""

from __future__ import annotations

import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .image_batch import (
    BatchItem,
    BatchSettings,
    BuiltPrompt,
    ImageBatchGenerator,
)
from .pipeline_base import IMAGE_GEN_AVAILABLE, PipelineMixin
from .run_config import ComicRunConfig

PAGE_EDITS_FILE = "page-edits.yaml"
PAGE_HISTORY_DIR = "page-history"

_EDIT_PROMPT = """\
Edit the attached comic page. Make only this change:

{changes}

Everything else stays exactly as it is in the attached page: panel layout and borders, \
all other figures, faces, clothing, backgrounds, colours, line work, and every balloon, \
caption and sound effect with its wording, lettering and position. Return the complete \
page in the same framing."""


def _page_id(page_number: int) -> str:
    return f"page-{page_number:03d}"


def _edit_prompt(instructions: list[str]) -> str:
    """The prompt for one page; several instructions become a list."""
    if len(instructions) == 1:
        return _EDIT_PROMPT.format(changes=instructions[0])
    changes = "\n".join(f"- {text}" for text in instructions)
    return _EDIT_PROMPT.replace("this change", "these changes").format(changes=changes)


class ComicEditMixin(PipelineMixin):
    """Mixin holding the ``edit`` step of the comic pipeline."""

    def _archive_page(self, page: Path) -> Path:
        """Move a page image to the history folder under the next free version."""
        history = self.output_dir / PAGE_HISTORY_DIR
        history.mkdir(exist_ok=True)
        version = 1
        while list(history.glob(f"{page.stem}.v{version}.*")):
            version += 1
        return page.rename(history / f"{page.stem}.v{version}{page.suffix}")

    def run_comic_edits(
        self, config: ComicRunConfig, *, image_model: str | None
    ) -> None:
        """Apply ``config.page_edits`` to the finished pages.

        A page whose edit fails keeps its image.

        Raises:
            ValueError: If a page to edit has no image. Checked before any call.
        """
        if not IMAGE_GEN_AVAILABLE:
            print("[edit] Image generation not available (missing pixbridge package)")
            return

        from pixbridge.models import GenerationNotes, ImagePrompt

        images_dir = self.output_dir / "images"
        pages: dict[int, Path] = {}
        for number in config.page_edits:
            found = sorted(images_dir.glob(f"{_page_id(number)}.*"))
            if not found:
                raise ValueError(f"Page {number} has no image in {images_dir} to edit")
            pages[number] = found[0]

        def build(page_number: int) -> BuiltPrompt:
            return BuiltPrompt(
                ImagePrompt(
                    full_prompt=_edit_prompt(config.page_edits[page_number]),
                    generation_notes=GenerationNotes(
                        aspect_ratio=config.aspect_ratio, key_requirements=[]
                    ),
                ),
                ref_paths=[pages[page_number]],
            )

        log = self._load_yaml(PAGE_EDITS_FILE) or {"edits": []}
        # Rendered next to the pages, so that a failed call leaves them untouched.
        with tempfile.TemporaryDirectory(dir=self.output_dir, prefix=".edit-") as tmp:
            batch = ImageBatchGenerator(
                client_factory=lambda: self._make_image_client(config.provider),
                failure_sink=self.image_failures,
                images_dir=Path(tmp),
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
                BatchItem(index=number, item_id=_page_id(number), payload=number)
                for number in sorted(pages)
            ]
            print(f"[edit] Editing {len(items)} page(s)")
            if config.concurrency <= 1:
                batch.run_sequential(items)
            else:
                work_items, _ = batch.build_preloaded_work_items(items, force=True)
                batch.run_concurrent(work_items, num_consumers=config.concurrency)

            for number in sorted(pages):
                edited = next(Path(tmp).glob(f"{_page_id(number)}.*"), None)
                if edited is None:
                    print(f"[edit] Page {number}: failed, the page is unchanged")
                    continue
                previous = self._archive_page(pages[number])
                edited.rename(images_dir / edited.name)
                print(f"[edit] Page {number}: edited, previous version: {previous}")
                log["edits"].append(
                    {
                        "page_number": number,
                        "instructions": config.page_edits[number],
                        "previous": previous.relative_to(self.output_dir).as_posix(),
                        "provider": config.provider,
                        "model": image_model,
                        "size": config.size,
                        "quality": config.quality,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
                )
        self._save_yaml(log, PAGE_EDITS_FILE)
