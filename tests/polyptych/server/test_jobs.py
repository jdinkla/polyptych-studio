"""Job lifecycle tests with the pipeline subprocess fully mocked.

``JobManager.run`` shells out via ``asyncio.create_subprocess_exec`` and streams
the child's stdout line-by-line into ``job.log`` / SSE subscribers. We replace
that call with a fake process so no real CLI runs and no API keys are needed,
then assert the queued -> running -> done / error transitions, log capture,
returncode/error fields, persistence, and disk restore.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from polyptych.server import jobs as jobs_module
from polyptych.server.jobs import Job, JobManager
from polyptych.server.models import JobConfig, JobStatus


class _FakeStdout:
    """Async-iterable stdout yielding the given byte lines."""

    def __init__(self, lines: list[bytes]):
        self._lines = list(lines)

    def __aiter__(self):
        return self

    async def __anext__(self) -> bytes:
        if not self._lines:
            raise StopAsyncIteration
        return self._lines.pop(0)


class _FakeProc:
    def __init__(self, lines: list[bytes], returncode: int):
        self.stdout = _FakeStdout(lines)
        self._returncode = returncode

    async def wait(self) -> int:
        return self._returncode


def _patch_subprocess(
    monkeypatch: pytest.MonkeyPatch,
    *,
    lines: list[bytes],
    returncode: int,
    raises: Exception | None = None,
) -> dict:
    """Replace asyncio.create_subprocess_exec; capture the argv it was called with."""
    captured: dict = {}

    async def fake_exec(*args, **kwargs):  # noqa: ANN002, ANN003
        captured["args"] = args
        captured["kwargs"] = kwargs
        if raises is not None:
            raise raises
        return _FakeProc(lines, returncode)

    monkeypatch.setattr(jobs_module.asyncio, "create_subprocess_exec", fake_exec)
    return captured


def _new_job(manager: JobManager) -> Job:
    return manager.create(JobConfig(pipeline="slide"), "essay.md", b"# Essay\n\nhi")


# --------------------------------------------------------------------------- #
# create
# --------------------------------------------------------------------------- #


def test_create_writes_source_and_persists(manager: JobManager) -> None:
    job = _new_job(manager)
    assert job.status is JobStatus.queued
    assert job.source_path.read_bytes() == b"# Essay\n\nhi"
    assert job.source_name == "essay.md"
    # job.json snapshot written
    assert (job.dir / "job.json").exists()
    assert manager.get(job.id) is job


def test_create_sanitizes_source_name(manager: JobManager) -> None:
    job = manager.create(JobConfig(pipeline="slide"), "../../evil.md", b"x")
    assert job.source_name == "evil.md"
    # Source landed inside the job dir, not outside it.
    assert job.source_path.resolve().is_relative_to(job.dir.resolve())


def test_create_rejects_unknown_pipeline(manager: JobManager) -> None:
    with pytest.raises(ValueError, match="Unknown pipeline"):
        manager.create(JobConfig(pipeline="nonsense"), "x.md", b"x")


# --------------------------------------------------------------------------- #
# run: success path
# --------------------------------------------------------------------------- #


def test_run_completed(manager: JobManager, monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _patch_subprocess(
        monkeypatch, lines=[b"step 1\n", b"step 2\n"], returncode=0
    )
    job = _new_job(manager)

    asyncio.run(manager.run(job))

    assert job.status is JobStatus.done
    assert job.returncode == 0
    assert job.error is None
    # First emitted line is the command echo; pipeline lines + success marker follow.
    assert any(line.startswith("$ ") for line in job.log)
    assert "step 1" in job.log
    assert "step 2" in job.log
    assert any("Pipeline finished" in line for line in job.log)
    # Subprocess invoked with the built command and the repo cwd.
    assert captured["args"] == tuple(job.command)
    assert captured["kwargs"]["env"]["PYTHONUNBUFFERED"] == "1"


def test_run_persists_terminal_state(
    manager: JobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_subprocess(monkeypatch, lines=[b"ok\n"], returncode=0)
    job = _new_job(manager)
    asyncio.run(manager.run(job))

    data = json.loads((job.dir / "job.json").read_text())
    assert data["status"] == "done"
    assert data["returncode"] == 0


# --------------------------------------------------------------------------- #
# run: failure paths
# --------------------------------------------------------------------------- #


def test_run_failed_nonzero_exit(
    manager: JobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_subprocess(monkeypatch, lines=[b"boom\n"], returncode=3)
    job = _new_job(manager)

    asyncio.run(manager.run(job))

    assert job.status is JobStatus.error
    assert job.returncode == 3
    assert "exited with code 3" in (job.error or "")
    assert any("✗" in line for line in job.log)


def test_run_failed_on_spawn_exception(
    manager: JobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_subprocess(
        monkeypatch, lines=[], returncode=0, raises=FileNotFoundError("uv missing")
    )
    job = _new_job(manager)

    asyncio.run(manager.run(job))

    assert job.status is JobStatus.error
    assert "uv missing" in (job.error or "")


def test_run_spawn_exception_is_logged(
    manager: JobManager,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An unexpected exception during job.run must be logged with a stack trace."""
    import logging

    _patch_subprocess(
        monkeypatch, lines=[], returncode=0, raises=RuntimeError("spawn failed")
    )
    job = _new_job(manager)

    with caplog.at_level(logging.ERROR, logger="polyptych.server.jobs"):
        asyncio.run(manager.run(job))

    assert job.status is JobStatus.error
    # logger.exception records the exc_info tuple, not just the message string.
    assert any(r.exc_info is not None for r in caplog.records)


def test_restore_corrupt_metadata_logs_warning(
    jobs_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A corrupt job.json must log a warning (not silently discard)."""
    import logging

    job_dir = jobs_root / "corrupt01"
    job_dir.mkdir()
    (job_dir / "job.json").write_text("{not valid json")

    with caplog.at_level(logging.WARNING, logger="polyptych.server.jobs"):
        result = Job.restore(job_dir)

    assert result is None
    assert any(
        "corrupt" in r.message.lower() or "restore" in r.message.lower()
        for r in caplog.records
    )


# --------------------------------------------------------------------------- #
# streaming
# --------------------------------------------------------------------------- #


def test_stream_replays_then_ends(
    manager: JobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A finished job's stream() yields the retained log and then stops."""
    _patch_subprocess(monkeypatch, lines=[b"a\n", b"b\n"], returncode=0)
    job = _new_job(manager)
    asyncio.run(manager.run(job))

    async def collect() -> list[str]:
        return [line async for line in job.stream()]

    lines = asyncio.run(collect())
    assert "a" in lines and "b" in lines
    # No infinite loop: a terminal job returns after replay.
    assert lines == list(job.log)


def test_stream_live_subscriber(manager: JobManager) -> None:
    """A live subscriber receives emitted lines and the end sentinel."""
    job = Job("live01", JobConfig(pipeline="slide"), "s.md", Path("/tmp/s.md"))
    job.dir = Path("/tmp/live01")  # never written to in this test

    async def scenario() -> list[str]:
        received: list[str] = []
        agen = job.stream()

        # Prime the generator past the (empty) replay and onto the live queue.
        async def consume() -> None:
            async for line in agen:
                received.append(line)

        task = asyncio.create_task(consume())
        await asyncio.sleep(0)  # let the consumer subscribe
        job.emit("hello")
        job.emit("world")
        await asyncio.sleep(0)
        job._broadcast_end()
        await asyncio.wait_for(task, timeout=1.0)
        return received

    received = asyncio.run(scenario())
    assert received == ["hello", "world"]


# --------------------------------------------------------------------------- #
# restore from disk
# --------------------------------------------------------------------------- #


def test_restore_from_job_json(
    manager: JobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_subprocess(monkeypatch, lines=[b"done\n"], returncode=0)
    job = _new_job(manager)
    asyncio.run(manager.run(job))

    # A brand-new manager should rebuild the job from its persisted job.json.
    fresh = JobManager()
    restored = fresh.get(job.id)
    assert restored is not None
    assert restored.status is JobStatus.done
    assert restored.returncode == 0
    assert "done" in restored.log


def test_restore_running_job_reconciled_to_terminal(jobs_root: Path) -> None:
    """A job recorded as 'running' (subprocess died on restart) reconciles.

    Without images/manifest it becomes 'error'; the directory is the job id.
    """
    job_dir = jobs_root / "stale01"
    job_dir.mkdir()
    (job_dir / "job.json").write_text(
        json.dumps(
            {
                "id": "stale01",
                "config": {"pipeline": "slide"},
                "source_name": "s.md",
                "created_at": "2026-01-01T00:00:00+00:00",
                "status": "running",
                "returncode": None,
                "error": None,
                "command": [],
                "log": [],
            }
        )
    )
    restored = Job.restore(job_dir)
    assert restored is not None
    assert restored.status is JobStatus.error
    assert "restart" in (restored.error or "")


def test_restore_running_job_with_manifest_is_done(jobs_root: Path) -> None:
    job_dir = jobs_root / "stale02"
    job_dir.mkdir()
    (job_dir / "manifest.yaml").write_text("pipeline: slide\n")
    (job_dir / "job.json").write_text(
        json.dumps(
            {
                "id": "stale02",
                "config": {"pipeline": "slide"},
                "source_name": "s.md",
                "created_at": "2026-01-01T00:00:00+00:00",
                "status": "running",
                "returncode": None,
                "error": None,
                "command": [],
                "log": [],
            }
        )
    )
    restored = Job.restore(job_dir)
    assert restored is not None
    assert restored.status is JobStatus.done


def test_restore_skips_dirs_without_run_artifacts(jobs_root: Path) -> None:
    empty = jobs_root / "empty01"
    empty.mkdir()
    assert Job.restore(empty) is None


# --------------------------------------------------------------------------- #
# ghost-job validation
# --------------------------------------------------------------------------- #


def test_restore_valid_job_json_is_unaffected(jobs_root: Path) -> None:
    """AC#2 — a job restored from a valid job.json is completely unaffected.

    Status, returncode, error, command, and log must all round-trip exactly.
    """
    job_dir = jobs_root / "valid01"
    job_dir.mkdir()
    (job_dir / "job.json").write_text(
        json.dumps(
            {
                "id": "valid01",
                "config": {"pipeline": "slide"},
                "source_name": "essay.md",
                "created_at": "2026-01-01T00:00:00+00:00",
                "status": "done",
                "returncode": 0,
                "error": None,
                "command": ["uv", "run", "polyptych", "deck", "essay.md"],
                "log": ["step 1", "Pipeline finished."],
            }
        )
    )
    restored = Job.restore(job_dir)
    assert restored is not None
    assert restored.status is JobStatus.done
    assert restored.returncode == 0
    assert restored.error is None
    assert restored.command == ["uv", "run", "polyptych", "deck", "essay.md"]
    assert "step 1" in restored.log
    assert "Pipeline finished." in restored.log


def test_restore_manifest_only_valid_source_present(jobs_root: Path) -> None:
    """AC#1 (happy path) — manifest-only restore succeeds when source file exists.

    The job must be status=done with returncode=0 and a recovery log line.
    """
    job_dir = jobs_root / "monly01"
    job_dir.mkdir()
    (job_dir / "manifest.yaml").write_text(
        "pipeline: infographic\nsource: essay.md\ntimestamp: '2026-02-01T12:00:00+00:00'\n"
    )
    source_dir = job_dir / "_source"
    source_dir.mkdir()
    (source_dir / "essay.md").write_text("# Essay\n")

    restored = Job.restore(job_dir)
    assert restored is not None
    assert restored.status is JobStatus.done
    assert restored.returncode == 0
    assert restored.source_name == "essay.md"
    assert any("recovered" in line for line in restored.log)


def test_restore_manifest_only_missing_source_is_errored(jobs_root: Path) -> None:
    """AC#1 — manifest-only restore with missing source file is marked errored.

    The job must be status=error with an explanatory error message rather than
    appearing as a normal done job.
    """
    job_dir = jobs_root / "monly02"
    job_dir.mkdir()
    (job_dir / "manifest.yaml").write_text("pipeline: slide\nsource: missing.md\n")
    # _source/ dir is absent — source file does not exist

    restored = Job.restore(job_dir)
    assert restored is not None
    assert restored.status is JobStatus.error
    assert restored.error is not None
    assert "metadata lost" in restored.error.lower()
    assert "missing.md" in restored.error


def test_restore_corrupted_manifest_is_errored(
    jobs_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """AC#1 / AC#3 — corrupted manifest.yaml produces an errored job (not a crash).

    The job must be status=error and a warning must be logged.
    """
    import logging

    job_dir = jobs_root / "corrupt02"
    job_dir.mkdir()
    (job_dir / "manifest.yaml").write_text("pipeline: slide\n  bad indent: [unclosed")

    with caplog.at_level(logging.WARNING, logger="polyptych.server.jobs"):
        restored = Job.restore(job_dir)

    assert restored is not None
    assert restored.status is JobStatus.error
    assert restored.error is not None
    assert "metadata lost" in restored.error.lower()
    assert any(
        "manifest" in r.message.lower()
        or "parse" in r.message.lower()
        or "corrupt" in r.message.lower()
        for r in caplog.records
    )


def test_restore_corrupt_job_json_does_not_crash(
    jobs_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """AC#3 — a corrupt job.json returns None without crashing the server.

    JobManager._restore wraps each directory in suppress(Exception), but the
    individual Job.restore call must also handle this cleanly and log a warning.
    """
    import logging

    job_dir = jobs_root / "corrupt03"
    job_dir.mkdir()
    (job_dir / "job.json").write_text("{not valid json at all")

    with caplog.at_level(logging.WARNING, logger="polyptych.server.jobs"):
        result = Job.restore(job_dir)

    assert result is None
    assert any(
        "corrupt" in r.message.lower() or "restore" in r.message.lower()
        for r in caplog.records
    )
