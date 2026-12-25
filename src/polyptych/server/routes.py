"""API routes for the web backend (mounted under ``/api``)."""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from .jobs import JobLimitReachedError, manager
from .models import JobConfig, JobDetail, JobSummary
from .options import REPO_ROOT, get_options

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

# background task refs so fire-and-forget jobs aren't garbage collected
_tasks: set[asyncio.Task] = set()

# Reject uploads larger than this. Sources are markdown/text essays; 20 MB is far
# beyond any legitimate input and caps memory use for a localhost-bound server.
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
_UPLOAD_CHUNK = 1024 * 1024


async def _read_upload_limited(file: UploadFile) -> bytes:
    """Read an UploadFile in chunks, raising 413 once it exceeds the limit.

    Reading chunk-by-chunk (rather than ``await file.read()``) means an
    oversized body never gets fully buffered into memory: we stop and 413 as
    soon as we've seen one byte past the cap.
    """
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_UPLOAD_CHUNK)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Uploaded file exceeds the {MAX_UPLOAD_BYTES} byte limit",
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.get("/options")
def options() -> dict:
    return get_options()


@router.get("/jobs", response_model=list[JobSummary])
def list_jobs() -> list[JobSummary]:
    return manager.list()


@router.post("/jobs", response_model=JobSummary)
async def create_job(
    config: str = Form(...),
    file: UploadFile = File(...),
) -> JobSummary:
    try:
        cfg = JobConfig.model_validate_json(config)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed to parse job config JSON")
        raise HTTPException(status_code=422, detail=f"Invalid config: {exc}") from exc

    source_bytes = await _read_upload_limited(file)
    if not source_bytes:
        raise HTTPException(status_code=422, detail="Uploaded source file is empty")

    try:
        job = manager.create(cfg, file.filename or "source.md", source_bytes)
    except JobLimitReachedError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    task = asyncio.create_task(manager.run(job))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return job.summary()


@router.post("/jobs/{job_id}/cancel", response_model=JobSummary)
def cancel_job(job_id: str) -> JobSummary:
    """Cancel a running job.

    Kills the whole process group so child processes started by the CLI are
    also terminated. Returns the updated job summary.

    - 404 if the job id is unknown.
    - 409 if the job exists but is not in a running state.
    """
    try:
        job = manager.cancel(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job.summary()


@router.get("/jobs/{job_id}", response_model=JobDetail)
def get_job(job_id: str) -> JobDetail:
    job = manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job.detail()


@router.get("/jobs/{job_id}/events")
async def job_events(job_id: str) -> StreamingResponse:
    job = manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    async def gen():
        async for line in job.stream():
            yield f"data: {json.dumps({'line': line})}\n\n"
        yield f"event: end\ndata: {json.dumps({'status': job.status.value})}\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/jobs/{job_id}/files/{file_path:path}")
def job_file(job_id: str, file_path: str) -> FileResponse:
    job = manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    target = (job.dir / file_path).resolve()
    # is_relative_to (not str.startswith): a sibling dir like "<id>-other"
    # shares the string prefix of "<id>" but is outside the job dir.
    if not target.is_relative_to(job.dir.resolve()) or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(target)


@router.get("/assets/{asset_path:path}")
def asset(asset_path: str) -> FileResponse:
    """Serve read-only repo assets (style-transfer thumbnails)."""
    base = (REPO_ROOT / "prompts" / "style-transfer").resolve()
    target = (REPO_ROOT / asset_path).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        raise HTTPException(status_code=404, detail="Asset not found")
    return FileResponse(target)
