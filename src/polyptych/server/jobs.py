"""In-memory job manager that drives pipelines as subprocesses.

Each job shells out to ``uv run polyptych <subcommand> <source> --output-dir
<jobdir> [flags]`` so preset expansion, defaults, and ``manifest.yaml`` exactly
match the CLI. stdout is streamed line-by-line to any connected SSE clients and
retained so late subscribers can replay from the start.

Timeout
-------
``JOB_TIMEOUT_SECONDS`` (env var) caps the wall-clock runtime of every job.
Default: 14 400 s (4 hours). On expiry the subprocess process group is killed
and the job is marked as ``error`` with a timeout message. Set to ``0`` to
disable the timeout entirely.

Concurrency cap
---------------
``JOB_MAX_CONCURRENT`` (env var) caps how many jobs may be queued or running
at once (default: 3). ``JobManager.create`` raises ``JobLimitReachedError``
when the cap is reached, which the API maps to HTTP 429. Set to ``0`` to
disable the cap entirely.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import signal
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from .models import GeneratedImage, JobConfig, JobDetail, JobStatus, JobSummary
from .options import REPO_ROOT, subcommand_for

logger = logging.getLogger(__name__)

JOBS_ROOT = REPO_ROOT / "generated" / "_web"
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
MAX_LOG_LINES = 5000
METADATA_FILE = "job.json"

# Default maximum job duration: 4 hours.  Override with JOB_TIMEOUT_SECONDS=0
# to disable entirely.
_DEFAULT_TIMEOUT = 4 * 60 * 60  # seconds

# Default cap on concurrently active (queued or running) jobs.  Each job calls
# paid image/text APIs, so an accidental fan-out is an expensive mistake.
# Override with JOB_MAX_CONCURRENT; set to 0 to disable the cap entirely.
_DEFAULT_MAX_CONCURRENT = 3


class JobLimitReachedError(Exception):
    """Raised by JobManager.create when the concurrent-job cap is reached."""


def _get_max_concurrent_jobs() -> int | None:
    """Return the configured concurrent-job cap, or None to disable."""
    raw = os.environ.get("JOB_MAX_CONCURRENT", "")
    try:
        val = int(raw) if raw.strip() else _DEFAULT_MAX_CONCURRENT
    except ValueError:
        logger.warning(
            "JOB_MAX_CONCURRENT=%r is not a valid integer; using default %s",
            raw,
            _DEFAULT_MAX_CONCURRENT,
        )
        val = _DEFAULT_MAX_CONCURRENT
    return None if val <= 0 else val


def _get_timeout() -> float | None:
    """Return the configured timeout in seconds, or None to disable."""
    raw = os.environ.get("JOB_TIMEOUT_SECONDS", "")
    try:
        val = float(raw) if raw.strip() else _DEFAULT_TIMEOUT
    except ValueError:
        logger.warning(
            "JOB_TIMEOUT_SECONDS=%r is not a valid number; using default %s s",
            raw,
            _DEFAULT_TIMEOUT,
        )
        val = _DEFAULT_TIMEOUT
    return None if val <= 0 else val


def _kill_process_group(pid: int) -> None:
    """Send SIGKILL to the entire process group of *pid* (POSIX / macOS)."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(os.getpgid(pid), signal.SIGKILL)


class Job:
    def __init__(
        self, job_id: str, config: JobConfig, source_name: str, source_path: Path
    ):
        self.id = job_id
        self.config = config
        self.source_name = source_name
        self.source_path = source_path
        self.dir = JOBS_ROOT / job_id
        self.status: JobStatus = JobStatus.queued
        self.created_at = datetime.now(timezone.utc).isoformat()
        self.error: str | None = None
        self.returncode: int | None = None
        self.command: list[str] = []
        self.log: deque[str] = deque(maxlen=MAX_LOG_LINES)
        self._subscribers: list[asyncio.Queue[str | None]] = []
        # Set while the subprocess is alive; cleared on exit.
        self._proc: asyncio.subprocess.Process | None = None

    def cancel(self) -> bool:
        """Kill the running subprocess process group and mark the job cancelled.

        Returns True if cancellation was requested (job was running), False if
        the job is not in a running state.  The actual status transition to
        ``cancelled`` completes asynchronously in ``JobManager.run`` after the
        process exits.
        """
        if self.status is not JobStatus.running:
            return False
        if self._proc is not None and self._proc.pid is not None:
            _kill_process_group(self._proc.pid)
        # Set status immediately so callers see the change right away and so
        # the run() coroutine can detect that cancellation was requested.
        self.status = JobStatus.cancelled
        return True

    # --- log streaming ----------------------------------------------------
    def emit(self, line: str) -> None:
        self.log.append(line)
        for q in list(self._subscribers):
            q.put_nowait(line)

    def _broadcast_end(self) -> None:
        for q in list(self._subscribers):
            q.put_nowait(None)

    async def stream(self):
        """Yield existing log lines, then live ones until the job finishes."""
        q: asyncio.Queue[str | None] = asyncio.Queue()
        for line in list(self.log):
            yield line
        if self.status in (JobStatus.done, JobStatus.error, JobStatus.cancelled):
            return
        self._subscribers.append(q)
        try:
            while True:
                line = await q.get()
                if line is None:
                    return
                yield line
        finally:
            with contextlib.suppress(ValueError):
                self._subscribers.remove(q)

    # --- serialization ----------------------------------------------------
    def summary(self) -> JobSummary:
        return JobSummary(
            id=self.id,
            pipeline=self.config.pipeline,
            status=self.status,
            source_name=self.source_name,
            created_at=self.created_at,
            error=self.error,
            returncode=self.returncode,
        )

    def detail(self) -> JobDetail:
        return JobDetail(
            **self.summary().model_dump(),
            config=self.config,
            manifest=self._read_manifest(),
            images=self._collect_images(),
            command=self.command,
        )

    def _read_manifest(self) -> dict[str, Any] | None:
        path = self.dir / "manifest.yaml"
        if not path.exists():
            return None
        with contextlib.suppress(Exception):
            with path.open() as f:
                return yaml.safe_load(f)
        return None

    def _collect_images(self) -> list[GeneratedImage]:
        images_dir = self.dir / "images"
        if not images_dir.exists():
            return []
        out: list[GeneratedImage] = []
        for img in sorted(images_dir.rglob("*")):
            if img.suffix.lower() not in IMAGE_SUFFIXES:
                continue
            rel = img.relative_to(self.dir).as_posix()
            out.append(
                GeneratedImage(
                    name=img.name,
                    url=f"/api/jobs/{self.id}/files/{rel}",
                    prompt=self._find_prompt(img),
                )
            )
        return out

    def _find_prompt(self, img: Path) -> str | None:
        """Best-effort: match an image to a prompt file by stem."""
        prompts_dir = self.dir / "prompts"
        if not prompts_dir.exists():
            return None
        for ext in (".txt", ".md"):
            cand = prompts_dir / f"{img.stem}{ext}"
            if cand.exists():
                with contextlib.suppress(Exception):
                    return cand.read_text().strip()
        return None

    # --- persistence ------------------------------------------------------
    def persist(self) -> None:
        """Write a small job.json snapshot so the run survives a server restart."""
        data = {
            "id": self.id,
            "config": self.config.model_dump(),
            "source_name": self.source_name,
            "created_at": self.created_at,
            "status": self.status.value,
            "returncode": self.returncode,
            "error": self.error,
            "command": self.command,
            "log": list(self.log),
        }
        with contextlib.suppress(Exception):
            self.dir.mkdir(parents=True, exist_ok=True)
            (self.dir / METADATA_FILE).write_text(json.dumps(data))

    @classmethod
    def restore(cls, job_dir: Path) -> Job | None:
        """Rebuild a (detached, read-only) Job from an output directory.

        Prefers the persisted ``job.json``; falls back to reconstructing from
        ``manifest.yaml`` + images for jobs created before persistence existed.
        A job recorded as still ``running`` is reconciled to a terminal state,
        since its subprocess did not survive the restart.
        """
        job_id = job_dir.name
        meta_path = job_dir / METADATA_FILE
        has_images = (
            any((job_dir / "images").glob(f"*{s}") for s in IMAGE_SUFFIXES)
            if (job_dir / "images").exists()
            else False
        )
        has_manifest = (job_dir / "manifest.yaml").exists()

        if meta_path.exists():
            try:
                data = json.loads(meta_path.read_text())
                config = JobConfig(**data["config"])
            except Exception:  # noqa: BLE001
                logger.warning(
                    "Could not restore job from %s — metadata corrupt or unreadable",
                    meta_path,
                    exc_info=True,
                )
                return None
            source_name = data.get("source_name", "source.md")
            job = cls(job_id, config, source_name, job_dir / "_source" / source_name)
            job.created_at = data.get("created_at", job.created_at)
            job.returncode = data.get("returncode")
            job.error = data.get("error")
            job.command = data.get("command", [])
            for line in data.get("log", []):
                job.log.append(line)
            status = data.get("status", JobStatus.done.value)
            if status in (JobStatus.running.value, JobStatus.queued.value):
                # Process is gone after a restart — reconcile to a terminal state.
                if has_images or has_manifest:
                    job.status = JobStatus.done
                else:
                    job.status = JobStatus.error
                    job.error = job.error or "Interrupted by a server restart"
            else:
                # cancelled / done / error — restore as-is.
                job.status = JobStatus(status)
            return job

        # Fallback: no job.json. Only reconstruct dirs that look like real runs.
        if not (has_manifest or has_images):
            return None
        manifest: dict[str, Any] = {}
        manifest_corrupt = False
        if has_manifest:
            try:
                with (job_dir / "manifest.yaml").open() as f:
                    manifest = yaml.safe_load(f) or {}
            except Exception:  # noqa: BLE001
                manifest_corrupt = True
                logger.warning(
                    "Could not parse manifest.yaml for job %s — marking as errored",
                    job_id,
                    exc_info=True,
                )
        pipeline = manifest.get("pipeline") or "slide"
        source_name = manifest.get("source") or "source.md"
        created_at = manifest.get("timestamp")
        if not created_at:
            with contextlib.suppress(Exception):
                created_at = datetime.fromtimestamp(
                    job_dir.stat().st_mtime, timezone.utc
                ).isoformat()
        source_path = job_dir / "_source" / source_name
        job = cls(
            job_id,
            JobConfig(pipeline=pipeline),
            source_name,
            source_path,
        )
        if created_at:
            job.created_at = created_at

        # Validate the fallback-restored job: mark it errored if essential state
        # is unrecoverable so it does not appear as a normal runnable job.
        if manifest_corrupt:
            job.status = JobStatus.error
            job.error = (
                "job metadata lost; restored from manifest without command/log"
                " (manifest.yaml could not be parsed)"
            )
            job.emit(f"✗ {job.error}")
            return job
        if not source_path.exists():
            job.status = JobStatus.error
            job.error = (
                "job metadata lost; restored from manifest without command/log"
                f" (source file missing: {source_name})"
            )
            job.emit(f"✗ {job.error}")
            return job

        job.status = JobStatus.done
        job.returncode = 0
        job.emit("(recovered from disk — log not retained for this run)")
        return job


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._restore()

    def _restore(self) -> None:
        """Repopulate the registry from disk so restarts aren't destructive."""
        if not JOBS_ROOT.exists():
            return
        for d in sorted(JOBS_ROOT.iterdir()):
            if not d.is_dir() or d.name.startswith((".", "_")):
                continue
            with contextlib.suppress(Exception):
                job = Job.restore(d)
                if job is not None:
                    self._jobs[job.id] = job

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def list(self) -> list[JobSummary]:
        return [
            j.summary()
            for j in sorted(
                self._jobs.values(), key=lambda j: j.created_at, reverse=True
            )
        ]

    def cancel(self, job_id: str) -> Job | None:
        """Cancel a running job by id.

        Returns the job if cancellation was requested, ``None`` if the job id is
        unknown, or raises ``ValueError`` if the job exists but is not running.
        """
        job = self._jobs.get(job_id)
        if job is None:
            return None
        if not job.cancel():
            raise ValueError(
                f"Job {job_id!r} is in state {job.status.value!r} and cannot be cancelled"
            )
        return job

    def active_count(self) -> int:
        """Number of jobs currently queued or running (terminal states excluded)."""
        return sum(
            1
            for j in self._jobs.values()
            if j.status in (JobStatus.queued, JobStatus.running)
        )

    def create(self, config: JobConfig, source_name: str, source_bytes: bytes) -> Job:
        if subcommand_for(config.pipeline) is None:
            raise ValueError(f"Unknown pipeline: {config.pipeline}")
        limit = _get_max_concurrent_jobs()
        if limit is not None and self.active_count() >= limit:
            raise JobLimitReachedError(
                f"Concurrent job limit reached ({self.active_count()}/{limit} "
                f"running). Wait for a job to finish or cancel one; the limit "
                f"is configurable via JOB_MAX_CONCURRENT."
            )
        job_id = uuid.uuid4().hex[:12]
        job_dir = JOBS_ROOT / job_id
        source_dir = job_dir / "_source"
        source_dir.mkdir(parents=True, exist_ok=True)
        safe_name = Path(source_name).name or "source.md"
        source_path = source_dir / safe_name
        source_path.write_bytes(source_bytes)
        job = Job(job_id, config, safe_name, source_path)
        self._jobs[job_id] = job
        job.persist()
        return job

    def build_command(self, job: Job) -> list[str]:
        c = job.config
        sub = subcommand_for(c.pipeline)
        cmd = [
            "uv",
            "run",
            "polyptych",
            sub,
            str(job.source_path),
            "--output-dir",
            str(job.dir),
        ]
        flag_map: list[tuple[str, Any]] = [
            ("--image-preset", c.imagePreset),
            ("--pipeline-preset", c.pipelinePreset),
            ("--provider", c.provider),
            ("--size", c.size),
            ("--aspect-ratio", c.aspectRatio),
            ("--quality", c.quality),
            ("--output-format", c.outputFormat),
            ("--compression", c.compression),
            ("--image-model", c.imageModel),
            ("--style", c.style),
            ("--variants", c.variants),
        ]
        for flag, value in flag_map:
            if value is not None and value != "":
                cmd += [flag, str(value)]
        return cmd

    async def run(self, job: Job) -> None:
        job.command = self.build_command(job)
        job.status = JobStatus.running
        job.emit(f"$ {' '.join(job.command)}")
        job.persist()
        timeout = _get_timeout()
        try:
            proc = await asyncio.create_subprocess_exec(
                *job.command,
                cwd=str(REPO_ROOT),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                # start_new_session=True puts the subprocess in its own process
                # group so we can killpg() the whole tree on cancel/timeout.
                start_new_session=True,
                # Force the child to flush stdout line-by-line; otherwise Python
                # block-buffers when writing to a pipe and the live log appears
                # frozen until the process exits.
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
            )
            job._proc = proc
            assert proc.stdout is not None

            async def _read_stdout() -> None:
                async for raw in proc.stdout:  # type: ignore[union-attr]
                    job.emit(raw.decode(errors="replace").rstrip("\n"))

            try:
                await asyncio.wait_for(_read_stdout(), timeout=timeout)
            except TimeoutError:
                # Kill the whole process group before marking the job.
                if proc.pid is not None:
                    _kill_process_group(proc.pid)
                job.status = JobStatus.error
                timeout_msg = (
                    f"Job exceeded the maximum allowed duration "
                    f"({int(timeout or 0)} s) and was terminated"  # type: ignore[arg-type]
                )
                job.error = timeout_msg
                job.emit(f"✗ {timeout_msg}")
                await proc.wait()
                return

            job.returncode = await proc.wait()

            # Honour an external cancellation that arrived while we were reading
            # stdout (cancel() already set status to cancelled).
            if job.status is JobStatus.cancelled:
                job.emit("✗ Job was cancelled.")
            elif job.returncode == 0:
                job.status = JobStatus.done
                job.emit("✓ Pipeline finished.")
            else:
                job.status = JobStatus.error
                job.error = f"Pipeline exited with code {job.returncode}"
                job.emit(f"✗ {job.error}")
        except Exception as exc:  # noqa: BLE001
            logger.exception("Unexpected error running job %s", job.id)
            if job.status is not JobStatus.cancelled:
                job.status = JobStatus.error
                job.error = str(exc)
                job.emit(f"✗ {exc}")
        finally:
            job._proc = None
            job.persist()
            job._broadcast_end()


manager = JobManager()
