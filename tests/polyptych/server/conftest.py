"""Fixtures for the FastAPI server tests.

The production server keeps a module-level ``manager = JobManager()`` singleton
(see ``polyptych.server.jobs``) whose jobs live under ``REPO_ROOT/generated/_web``.
Tests must never write there, so every fixture here reroutes ``JOBS_ROOT`` to a
``tmp_path`` and installs a fresh, empty manager that both ``jobs`` and ``routes``
see. No real subprocess is ever spawned: ``run`` is exercised with the asyncio
subprocess machinery mocked out.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from polyptych.server import jobs as jobs_module
from polyptych.server import routes as routes_module
from polyptych.server.jobs import JobManager


@pytest.fixture
def jobs_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Reroute the jobs storage root into tmp_path for the duration of a test."""
    root = tmp_path / "_web"
    root.mkdir()
    monkeypatch.setattr(jobs_module, "JOBS_ROOT", root)
    return root


@pytest.fixture
def manager(jobs_root: Path, monkeypatch: pytest.MonkeyPatch) -> JobManager:
    """A fresh, empty JobManager wired into both the jobs module and routes.

    Because ``routes.py`` does ``from .jobs import manager`` (binding the name at
    import time), we have to patch the symbol in *both* modules.
    """
    mgr = JobManager()
    monkeypatch.setattr(jobs_module, "manager", mgr)
    monkeypatch.setattr(routes_module, "manager", mgr)
    return mgr


@pytest.fixture
def client(manager: JobManager):
    """TestClient bound to a freshly built app with the isolated manager."""
    from fastapi.testclient import TestClient

    from polyptych.server.main import create_app

    app = create_app()
    with TestClient(app) as c:
        yield c
