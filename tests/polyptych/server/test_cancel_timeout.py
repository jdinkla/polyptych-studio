"""Tests for job cancellation and timeout.

Covers:
- cancel a running job → status becomes cancelled, persisted
- cancel a finished/non-running job → ValueError (→ 409 at HTTP level)
- timeout expiry → job marked error with timeout message, subprocess killed
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from polyptych.server import jobs as jobs_module
from polyptych.server.jobs import Job, JobManager
from polyptych.server.models import JobConfig, JobStatus


# ---------------------------------------------------------------------------
# Helpers shared with test_jobs.py
# ---------------------------------------------------------------------------


class _FakeStdout:
    """Async-iterable stdout that blocks until released (simulates a slow process)."""

    def __init__(self, lines: list[bytes], *, block: bool = False):
        self._lines = list(lines)
        self._block = block
        self._event = asyncio.Event()

    def release(self) -> None:
        self._event.set()

    def __aiter__(self):
        return self

    async def __anext__(self) -> bytes:
        if self._block and not self._lines:
            await self._event.wait()
            raise StopAsyncIteration
        if not self._lines:
            raise StopAsyncIteration
        return self._lines.pop(0)


class _FakeProc:
    """Fake asyncio.Process with a controllable pid and returncode."""

    def __init__(
        self,
        lines: list[bytes],
        returncode: int,
        *,
        pid: int = 12345,
        block_stdout: bool = False,
    ):
        self.stdout = _FakeStdout(lines, block=block_stdout)
        self._returncode = returncode
        self.pid = pid
        self._wait_event = asyncio.Event()
        self._wait_event.set()  # default: returns immediately

    async def wait(self) -> int:
        await self._wait_event.wait()
        return self._returncode


def _patch_subprocess(
    monkeypatch: pytest.MonkeyPatch,
    *,
    lines: list[bytes],
    returncode: int,
    pid: int = 12345,
    block_stdout: bool = False,
) -> _FakeProc:
    """Replace asyncio.create_subprocess_exec with a fake process."""
    proc = _FakeProc(lines, returncode, pid=pid, block_stdout=block_stdout)

    async def fake_exec(*args, **kwargs):  # noqa: ANN002, ANN003
        return proc

    monkeypatch.setattr(jobs_module.asyncio, "create_subprocess_exec", fake_exec)
    return proc


def _new_job(manager: JobManager) -> Job:
    return manager.create(JobConfig(pipeline="slide"), "essay.md", b"# Essay\n\nhi")


# ---------------------------------------------------------------------------
# cancel: running job
# ---------------------------------------------------------------------------


def test_cancel_running_job_sets_cancelled_status(
    manager: JobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cancelling a running job transitions it to cancelled."""
    _patch_subprocess(monkeypatch, lines=[b"step\n"], returncode=0)
    job = _new_job(manager)

    asyncio.run(manager.run(job))

    # The subprocess completes naturally in the test (no real blocking), but we
    # can still test cancel() directly on a job we manually set to running.
    job2 = _new_job(manager)
    job2.status = JobStatus.running

    result = job2.cancel()
    assert result is True
    assert job2.status is JobStatus.cancelled


def test_cancel_records_cancelled_in_persisted_json(
    manager: JobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After run() completes with cancellation, job.json records 'cancelled'.

    The fake subprocess drains stdout immediately but blocks in wait() until
    the test calls cancel(), so the run() coroutine sees status==cancelled when
    it inspects the job after proc.wait() returns.
    """

    async def _scenario() -> Job:
        job = _new_job(manager)

        # Proc that blocks in wait() until we release it.
        proc = _FakeProc([], returncode=0, pid=99001)
        proc._wait_event.clear()  # make wait() block

        async def fake_exec(*args, **kwargs):  # noqa: ANN002, ANN003
            return proc

        monkeypatch.setattr(jobs_module.asyncio, "create_subprocess_exec", fake_exec)
        # Suppress the kill so it doesn't try a real killpg.
        monkeypatch.setattr(jobs_module, "_kill_process_group", lambda pid: None)

        run_task = asyncio.create_task(manager.run(job))
        # Yield twice so run() can spawn, read (empty) stdout, and block in wait().
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        # Cancel while run() is blocked in proc.wait().
        job.cancel()
        # Unblock proc.wait() so run() can complete.
        proc._wait_event.set()
        await run_task
        return job

    job = asyncio.run(_scenario())
    assert job.status is JobStatus.cancelled
    data = json.loads((job.dir / "job.json").read_text())
    assert data["status"] == "cancelled"


def test_cancel_kills_process_group(
    manager: JobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """cancel() calls _kill_process_group with the subprocess pid."""
    killed_pids: list[int] = []

    def fake_kill(pid: int) -> None:
        killed_pids.append(pid)

    monkeypatch.setattr(jobs_module, "_kill_process_group", fake_kill)

    job = _new_job(manager)
    job.status = JobStatus.running
    fake_proc = MagicMock()
    fake_proc.pid = 42000
    job._proc = fake_proc

    job.cancel()

    assert 42000 in killed_pids


# ---------------------------------------------------------------------------
# cancel: non-running job
# ---------------------------------------------------------------------------


def test_cancel_finished_job_raises_value_error(manager: JobManager) -> None:
    """Cancelling a done job raises ValueError (mapped to 409 at HTTP level)."""
    job = _new_job(manager)
    job.status = JobStatus.done

    with pytest.raises(ValueError, match="cannot be cancelled"):
        manager.cancel(job.id)


def test_cancel_unknown_job_returns_none(manager: JobManager) -> None:
    """Cancelling an unknown job id returns None (mapped to 404 at HTTP level)."""
    result = manager.cancel("doesnotexist")
    assert result is None


def test_cancel_error_job_raises_value_error(manager: JobManager) -> None:
    """Cancelling an errored job raises ValueError."""
    job = _new_job(manager)
    job.status = JobStatus.error

    with pytest.raises(ValueError, match="cannot be cancelled"):
        manager.cancel(job.id)


def test_cancel_queued_job_raises_value_error(manager: JobManager) -> None:
    """Cancelling a queued (not yet running) job raises ValueError."""
    job = _new_job(manager)
    assert job.status is JobStatus.queued

    with pytest.raises(ValueError, match="cannot be cancelled"):
        manager.cancel(job.id)


# ---------------------------------------------------------------------------
# timeout
# ---------------------------------------------------------------------------


def test_run_timeout_marks_job_error(
    manager: JobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A job that exceeds its timeout is marked error with a timeout message."""
    killed_pids: list[int] = []

    def fake_kill(pid: int) -> None:
        killed_pids.append(pid)

    monkeypatch.setattr(jobs_module, "_kill_process_group", fake_kill)
    # A very short timeout so the test stays fast.
    monkeypatch.setattr(jobs_module, "_get_timeout", lambda: 0.01)

    # The subprocess sleeps longer than the timeout by blocking stdout.
    proc = _FakeProc([], returncode=0, pid=55001, block_stdout=True)

    async def fake_exec(*args, **kwargs):  # noqa: ANN002, ANN003
        return proc

    monkeypatch.setattr(jobs_module.asyncio, "create_subprocess_exec", fake_exec)

    job = _new_job(manager)
    asyncio.run(manager.run(job))

    assert job.status is JobStatus.error
    assert job.error is not None
    assert (
        "exceeded" in job.error.lower()
        or "timeout" in job.error.lower()
        or "duration" in job.error.lower()
    )
    assert 55001 in killed_pids


def test_run_timeout_persisted(
    manager: JobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Timeout error state is written to job.json."""
    monkeypatch.setattr(jobs_module, "_kill_process_group", lambda pid: None)
    monkeypatch.setattr(jobs_module, "_get_timeout", lambda: 0.01)

    proc = _FakeProc([], returncode=0, pid=55002, block_stdout=True)

    async def fake_exec(*args, **kwargs):  # noqa: ANN002, ANN003
        return proc

    monkeypatch.setattr(jobs_module.asyncio, "create_subprocess_exec", fake_exec)

    job = _new_job(manager)
    asyncio.run(manager.run(job))

    data = json.loads((job.dir / "job.json").read_text())
    assert data["status"] == "error"
    assert data["error"] is not None


# ---------------------------------------------------------------------------
# restore: cancelled status survives restart
# ---------------------------------------------------------------------------


def test_restore_cancelled_job_stays_cancelled(jobs_root: Path) -> None:
    """A job persisted as 'cancelled' is restored with that status (not reconciled)."""
    job_dir = jobs_root / "cancel01"
    job_dir.mkdir()
    (job_dir / "job.json").write_text(
        json.dumps(
            {
                "id": "cancel01",
                "config": {"pipeline": "slide"},
                "source_name": "s.md",
                "created_at": "2026-01-01T00:00:00+00:00",
                "status": "cancelled",
                "returncode": None,
                "error": None,
                "command": [],
                "log": [],
            }
        )
    )
    restored = Job.restore(job_dir)
    assert restored is not None
    assert restored.status is JobStatus.cancelled


# ---------------------------------------------------------------------------
# HTTP-level tests for POST /api/jobs/{id}/cancel
# ---------------------------------------------------------------------------


def test_cancel_route_running_job_returns_200(client, manager: JobManager) -> None:
    """POST /api/jobs/{id}/cancel on a running job returns 200 with cancelled status."""
    job = manager.create(JobConfig(pipeline="slide"), "s.md", b"hi")
    job.status = JobStatus.running  # simulate a running job

    resp = client.post(f"/api/jobs/{job.id}/cancel")
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"


def test_cancel_route_finished_job_returns_409(client, manager: JobManager) -> None:
    """POST /api/jobs/{id}/cancel on a done job returns 409."""
    job = manager.create(JobConfig(pipeline="slide"), "s.md", b"hi")
    job.status = JobStatus.done

    resp = client.post(f"/api/jobs/{job.id}/cancel")
    assert resp.status_code == 409


def test_cancel_route_unknown_job_returns_404(client) -> None:
    """POST /api/jobs/{id}/cancel on an unknown id returns 404."""
    resp = client.post("/api/jobs/doesnotexist/cancel")
    assert resp.status_code == 404
