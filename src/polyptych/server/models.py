"""Pydantic models for the web API."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, model_validator

from . import options


class JobConfig(BaseModel):
    """Image/pipeline configuration chosen in the UI.

    Mirrors the common image-generation flag set. ``None`` means "not set" so the
    CLI's own preset/default resolution takes over — we never invent defaults here.

    Enum-like fields (provider/size/quality/aspectRatio/outputFormat and the
    preset catalogs) are validated against ``options.get_options()`` so an
    unknown value is rejected at request validation and never reaches the CLI. The
    ``style`` path is constrained to ``prompts/style-transfer/`` (see
    ``options.validate_style_path``).
    """

    pipeline: str
    imagePreset: str | None = None
    pipelinePreset: str | None = None
    provider: str | None = None
    size: str | None = None
    aspectRatio: str | None = None
    quality: str | None = None
    outputFormat: str | None = None
    compression: int | None = Field(default=None, ge=0, le=100)
    imageModel: str | None = None
    style: str | None = None  # repo-relative path to a style-transfer .md
    variants: int | None = Field(default=None, ge=1, le=5)

    @model_validator(mode="after")
    def _validate_against_catalog(self) -> JobConfig:
        opts = options.get_options()

        def check(field: str, value: str | None, allowed: set[str] | list[str]) -> None:
            if value is not None and value != "" and value not in allowed:
                raise ValueError(
                    f"{field}: unknown value {value!r}; allowed: {sorted(allowed)}"
                )

        check("provider", self.provider, opts["providers"])
        check("size", self.size, opts["sizes"])
        check("quality", self.quality, opts["qualities"])
        check("aspectRatio", self.aspectRatio, opts["aspectRatios"])
        check("outputFormat", self.outputFormat, opts["outputFormats"])
        check("imagePreset", self.imagePreset, options.image_preset_names())
        check(
            "pipelinePreset",
            self.pipelinePreset,
            options.pipeline_preset_names(self.pipeline),
        )

        if self.style is not None and self.style != "":
            options.validate_style_path(self.style)

        return self


class JobStatus(str, Enum):
    queued = "queued"
    running = "running"
    done = "done"
    error = "error"
    cancelled = "cancelled"


class JobSummary(BaseModel):
    id: str
    pipeline: str
    status: JobStatus
    source_name: str
    created_at: str
    error: str | None = None
    returncode: int | None = None


class GeneratedImage(BaseModel):
    name: str
    url: str
    prompt: str | None = None


class JobDetail(JobSummary):
    config: JobConfig
    manifest: dict[str, Any] | None = None
    images: list[GeneratedImage] = Field(default_factory=list)
    command: list[str] = Field(default_factory=list)
