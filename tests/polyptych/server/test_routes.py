"""HTTP-level tests for the FastAPI routes via TestClient.

Covers options, job creation/listing/status, file and asset serving, and—most
importantly—path-traversal hardening on the two file-serving endpoints. The
pipeline subprocess is mocked so ``POST /api/jobs`` never runs a real CLI.
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi import HTTPException

from polyptych.server import jobs as jobs_module
from polyptych.server import options as options_module
from polyptych.server import routes as routes_module
from polyptych.server.jobs import JobManager
from polyptych.server.models import JobConfig


@pytest.fixture
def no_subprocess(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make manager.run a no-op so POST /api/jobs doesn't spawn anything."""

    async def fake_run(self, job):  # noqa: ANN001
        return None

    monkeypatch.setattr(JobManager, "run", fake_run)


# --------------------------------------------------------------------------- #
# options
# --------------------------------------------------------------------------- #


def test_get_options(client) -> None:
    resp = client.get("/api/options")
    assert resp.status_code == 200
    body = resp.json()
    for key in (
        "pipelines",
        "imagePresets",
        "pipelinePresets",
        "styles",
        "providers",
        "aspectRatios",
        "qualities",
        "outputFormats",
        "sizes",
    ):
        assert key in body
    names = {p["name"] for p in body["pipelines"]}
    assert names == {"slide", "infographic", "comic"}


def test_healthz(client) -> None:
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


# --------------------------------------------------------------------------- #
# job creation / listing / status
# --------------------------------------------------------------------------- #


def test_create_job(client, no_subprocess) -> None:
    resp = client.post(
        "/api/jobs",
        data={"config": json.dumps({"pipeline": "slide"})},
        files={"file": ("essay.md", b"# Essay\n\nbody", "text/markdown")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["pipeline"] == "slide"
    assert body["source_name"] == "essay.md"
    assert body["status"] in ("queued", "running", "done")


def test_create_job_invalid_config(client) -> None:
    resp = client.post(
        "/api/jobs",
        data={"config": "{not json"},
        files={"file": ("essay.md", b"x", "text/markdown")},
    )
    assert resp.status_code == 422
    assert "Invalid config" in resp.json()["detail"]


def test_create_job_empty_file(client) -> None:
    resp = client.post(
        "/api/jobs",
        data={"config": json.dumps({"pipeline": "slide"})},
        files={"file": ("essay.md", b"", "text/markdown")},
    )
    assert resp.status_code == 422


def test_create_job_unknown_pipeline(client) -> None:
    resp = client.post(
        "/api/jobs",
        data={"config": json.dumps({"pipeline": "nope"})},
        files={"file": ("essay.md", b"hi", "text/markdown")},
    )
    assert resp.status_code == 422


# --------------------------------------------------------------------------- #
# input validation: style path, enums
# --------------------------------------------------------------------------- #


def _post_job(client, config: dict, body: bytes = b"# essay\n\nbody"):
    return client.post(
        "/api/jobs",
        data={"config": json.dumps(config)},
        files={"file": ("essay.md", body, "text/markdown")},
    )


@pytest.mark.parametrize(
    "style",
    [
        "../x",
        "prompts/style-transfer/../../secrets.md",
        "/etc/passwd",
        "prompts/style-transfer/../pyproject.toml",
        "../prompts/style-transfer/anime/anime-dark.md",
    ],
)
def test_create_job_style_traversal_rejected(client, no_subprocess, style: str) -> None:
    """A style path that escapes prompts/style-transfer/ must 4xx."""
    resp = _post_job(client, {"pipeline": "slide", "style": style})
    assert resp.status_code == 422
    assert "style" in resp.json()["detail"].lower()


def test_create_job_valid_style_accepted(client, no_subprocess) -> None:
    """The exact style path format the web UI submits is accepted.

    The SPA's StylePicker sends ``Style.path`` verbatim — the repo-relative
    posix path that options.py's ``_styles()`` emitted (e.g.
    ``prompts/style-transfer/<category>/<name>.md``). Pull a real one from the
    options catalog so this stays in lockstep with what the UI is populated from.
    """
    styles = options_module.get_options()["styles"]
    assert styles, "expected at least one style in the catalog"
    style_path = styles[0]["path"]
    assert style_path.startswith("prompts/style-transfer/")

    resp = _post_job(client, {"pipeline": "slide", "style": style_path})
    assert resp.status_code == 200


@pytest.mark.parametrize(
    "field,value",
    [
        ("provider", "bogus"),
        ("imagePreset", "no-such-preset"),
        ("size", "999x999"),
        ("quality", "ultra"),
        ("aspectRatio", "21:9"),
        ("outputFormat", "gif"),
        ("pipelinePreset", "no-such-preset"),
    ],
)
def test_create_job_unknown_enum_rejected(
    client, no_subprocess, field: str, value: str
) -> None:
    config = {"pipeline": "slide", field: value}
    resp = _post_job(client, config)
    assert resp.status_code == 422
    assert field.lower() in resp.json()["detail"].lower()


@pytest.mark.parametrize(
    "field,value",
    [
        ("provider", "openai"),
        ("imagePreset", "openai-low"),
        ("size", "1536x1024"),
        ("quality", "high"),
        ("aspectRatio", "16:9"),
        ("outputFormat", "png"),
        ("pipelinePreset", "fast"),  # slide supports `fast`
    ],
)
def test_create_job_valid_enum_accepted(
    client, no_subprocess, field: str, value: str
) -> None:
    resp = _post_job(client, {"pipeline": "slide", field: value})
    assert resp.status_code == 200


# --------------------------------------------------------------------------- #
# upload size limit
# --------------------------------------------------------------------------- #


def test_create_job_oversized_upload_rejected(client, no_subprocess) -> None:
    """An upload over the 20 MB limit must be rejected with 413."""
    from polyptych.server.routes import MAX_UPLOAD_BYTES

    big = b"x" * (MAX_UPLOAD_BYTES + 1)
    resp = _post_job(client, {"pipeline": "slide"}, body=big)
    assert resp.status_code == 413


def test_create_job_upload_at_limit_accepted(client, no_subprocess) -> None:
    """An upload exactly at the limit is fine (only > limit is rejected)."""
    from polyptych.server.routes import MAX_UPLOAD_BYTES

    body = b"x" * MAX_UPLOAD_BYTES
    resp = _post_job(client, {"pipeline": "slide"}, body=body)
    assert resp.status_code == 200


def test_list_and_get_job(client, manager: JobManager) -> None:
    job = manager.create(JobConfig(pipeline="infographic"), "s.md", b"hi")

    listed = client.get("/api/jobs")
    assert listed.status_code == 200
    assert any(j["id"] == job.id for j in listed.json())

    detail = client.get(f"/api/jobs/{job.id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["id"] == job.id
    assert body["pipeline"] == "infographic"
    assert body["config"]["pipeline"] == "infographic"


def test_get_missing_job_404(client) -> None:
    assert client.get("/api/jobs/doesnotexist").status_code == 404


# --------------------------------------------------------------------------- #
# file serving
# --------------------------------------------------------------------------- #


def test_job_file_serves_existing(client, manager: JobManager) -> None:
    job = manager.create(JobConfig(pipeline="slide"), "s.md", b"hi")
    (job.dir / "images").mkdir(parents=True, exist_ok=True)
    (job.dir / "images" / "slide-1.png").write_bytes(b"PNGDATA")

    resp = client.get(f"/api/jobs/{job.id}/files/images/slide-1.png")
    assert resp.status_code == 200
    assert resp.content == b"PNGDATA"


def test_job_file_missing_404(client, manager: JobManager) -> None:
    job = manager.create(JobConfig(pipeline="slide"), "s.md", b"hi")
    assert client.get(f"/api/jobs/{job.id}/files/nope.png").status_code == 404


def test_job_file_unknown_job_404(client) -> None:
    assert client.get("/api/jobs/ghost/files/x.png").status_code == 404


@pytest.mark.parametrize(
    "evil",
    [
        "../../../../etc/passwd",
        "..%2f..%2f..%2fetc%2fpasswd",
        "%2e%2e%2f%2e%2e%2fetc%2fpasswd",
        "..%2F..%2Fjob.json",
        "_source/../../../etc/passwd",
    ],
)
def test_job_file_path_traversal_rejected(
    client, manager: JobManager, evil: str
) -> None:
    """Traversal attempts must 4xx and must never read outside the job dir."""
    job = manager.create(JobConfig(pipeline="slide"), "s.md", b"secret")
    resp = client.get(f"/api/jobs/{job.id}/files/{evil}")
    # httpx normalizes raw "../" segments client-side; such URLs land on the
    # SPA catch-all (200 index.html) when build/web exists. The security
    # property is that the target file's content is never served.
    assert b"root:" not in resp.content
    if f"/jobs/{job.id}/files/" in resp.request.url.path:
        assert resp.status_code >= 400


def test_job_file_absolute_path_rejected(client, manager: JobManager) -> None:
    """An absolute path embedded in the path segment must not escape the dir."""
    job = manager.create(JobConfig(pipeline="slide"), "s.md", b"hi")
    # Encoded absolute path; FileResponse must not serve /etc/passwd.
    resp = client.get(f"/api/jobs/{job.id}/files/{quote('/etc/passwd', safe='')}")
    assert resp.status_code >= 400


def test_job_file_sibling_dir_escape_rejected(
    client, manager: JobManager, jobs_root: Path
) -> None:
    """A path resolving to a *sibling* job dir (shared prefix) must be rejected.

    ``str.startswith`` on the parent is the check in routes.py; a sibling like
    ``<jobs_root>/<id>X`` shares the prefix string but is a different dir. The
    traversal we send resolves outside job.dir, so it should 404 regardless.
    """
    job = manager.create(JobConfig(pipeline="slide"), "s.md", b"hi")
    sibling = jobs_root / f"{job.id}-other"
    sibling.mkdir()
    (sibling / "leak.txt").write_text("LEAK")
    resp = client.get(f"/api/jobs/{job.id}/files/../{job.id}-other/leak.txt")
    assert b"LEAK" not in resp.content
    # The client normalizes "../" away before the request reaches the route;
    # exercise the route handler directly to prove the sibling-prefix check.
    with pytest.raises(HTTPException) as exc_info:
        routes_module.job_file(job.id, f"../{job.id}-other/leak.txt")
    assert exc_info.value.status_code == 404


# --------------------------------------------------------------------------- #
# asset serving (repo style-transfer assets)
# --------------------------------------------------------------------------- #


def test_asset_serves_style_transfer_file(client) -> None:
    """Serve a real file under prompts/style-transfer/."""
    base = options_module.REPO_ROOT / "prompts" / "style-transfer"
    md = next(base.glob("*/*.md"), None)
    assert md is not None, "expected at least one style-transfer markdown"
    rel = md.relative_to(options_module.REPO_ROOT).as_posix()
    resp = client.get(f"/api/assets/{rel}")
    assert resp.status_code == 200


def test_asset_outside_base_rejected(client) -> None:
    """A repo file outside prompts/style-transfer must not be served."""
    resp = client.get("/api/assets/pyproject.toml")
    assert resp.status_code == 404


@pytest.mark.parametrize(
    "evil",
    [
        "../../../etc/passwd",
        "prompts/style-transfer/../../pyproject.toml",
        "..%2f..%2fpyproject.toml",
        quote("/etc/passwd", safe=""),
    ],
)
def test_asset_path_traversal_rejected(client, evil: str) -> None:
    resp = client.get(f"/api/assets/{evil}")
    # Client-side URL normalization may divert raw "../" forms to the SPA
    # catch-all (200 index.html); the target content must never be served.
    assert b"root:" not in resp.content
    assert b"[project]" not in resp.content
    if "/api/assets/" in resp.request.url.path:
        assert resp.status_code >= 400


@pytest.mark.parametrize(
    "evil",
    ["../../../etc/passwd", "prompts/style-transfer/../../pyproject.toml"],
)
def test_asset_traversal_rejected_at_route(evil: str) -> None:
    """Exercise the route handler directly, bypassing client URL normalization."""
    with pytest.raises(HTTPException) as exc_info:
        routes_module.asset(evil)
    assert exc_info.value.status_code == 404


# --------------------------------------------------------------------------- #
# SSE events endpoint
# --------------------------------------------------------------------------- #


def test_events_unknown_job_404(client) -> None:
    assert client.get("/api/jobs/ghost/events").status_code == 404


def test_events_streams_finished_job(client, manager: JobManager) -> None:
    """For a terminal job, the SSE stream replays the log then emits an end event."""
    job = manager.create(JobConfig(pipeline="slide"), "s.md", b"hi")
    job.emit("line one")
    job.emit("line two")
    job.status = jobs_module.JobStatus.done

    resp = client.get(f"/api/jobs/{job.id}/events")
    assert resp.status_code == 200
    text = resp.text
    assert "line one" in text
    assert "line two" in text
    assert "event: end" in text


# --------------------------------------------------------------------------- #
# exception logging in route handlers
# --------------------------------------------------------------------------- #


def test_create_job_invalid_config_logs_exception(
    client, caplog: pytest.LogCaptureFixture
) -> None:
    """An unparseable config JSON must be logged before returning 422."""
    import logging

    with caplog.at_level(logging.ERROR, logger="polyptych.server.routes"):
        resp = client.post(
            "/api/jobs",
            data={"config": "{not json"},
            files={"file": ("essay.md", b"x", "text/markdown")},
        )

    assert resp.status_code == 422
    assert "Invalid config" in resp.json()["detail"]
    assert any(r.exc_info is not None for r in caplog.records)


# --------------------------------------------------------------------------- #
# concurrent job limit
# --------------------------------------------------------------------------- #


def _post_slide_job(client):
    return client.post(
        "/api/jobs",
        data={"config": json.dumps({"pipeline": "slide"})},
        files={"file": ("essay.md", b"# Essay\n\nbody", "text/markdown")},
    )


class TestConcurrentJobLimit:
    def test_under_limit_accepts_jobs(self, client, no_subprocess, manager) -> None:
        for _ in range(2):
            assert _post_slide_job(client).status_code == 200
        assert manager.active_count() == 2

    def test_at_limit_returns_429_with_message(
        self, client, no_subprocess, manager
    ) -> None:
        for _ in range(3):  # default JOB_MAX_CONCURRENT is 3
            assert _post_slide_job(client).status_code == 200

        resp = _post_slide_job(client)

        assert resp.status_code == 429
        detail = resp.json()["detail"]
        assert "Concurrent job limit reached (3/3" in detail
        assert "JOB_MAX_CONCURRENT" in detail

    def test_terminal_jobs_free_their_slot(
        self, client, no_subprocess, manager
    ) -> None:
        from polyptych.server.models import JobStatus

        for _ in range(3):
            assert _post_slide_job(client).status_code == 200
        assert _post_slide_job(client).status_code == 429

        jobs = list(manager._jobs.values())
        jobs[0].status = JobStatus.done
        jobs[1].status = JobStatus.cancelled

        assert _post_slide_job(client).status_code == 200
        assert _post_slide_job(client).status_code == 200
        assert _post_slide_job(client).status_code == 429

    def test_limit_env_override(
        self, client, no_subprocess, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("JOB_MAX_CONCURRENT", "1")
        assert _post_slide_job(client).status_code == 200
        assert _post_slide_job(client).status_code == 429

    def test_limit_zero_disables_cap(
        self, client, no_subprocess, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("JOB_MAX_CONCURRENT", "0")
        for _ in range(5):
            assert _post_slide_job(client).status_code == 200

    def test_invalid_limit_falls_back_to_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("JOB_MAX_CONCURRENT", "many")
        assert jobs_module._get_max_concurrent_jobs() == 3
