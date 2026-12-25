"""Tests for ``JobManager.build_command`` and its agreement with the real CLI.

build_command turns a ``JobConfig`` into the exact ``uv run polyptych ...`` argv
the backend will spawn. Two classes of test here:

1. Exact-argv assertions for representative requests.
2. A drift guard that feeds build_command's output through the *real* argparse
   parser defined in ``polyptych.cli.main`` — so if the server ever emits a flag
   the CLI doesn't accept (or vice versa), parsing fails and the test fails.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from polyptych.server.jobs import Job, JobManager
from polyptych.server.models import JobConfig


def _make_job(config: JobConfig, tmp_path: Path) -> Job:
    """A Job with a stable source path / dir, no manager side effects."""
    job = Job("abc123", config, "essay.md", tmp_path / "src" / "essay.md")
    job.dir = tmp_path / "out"
    return job


# --------------------------------------------------------------------------- #
# Exact argv assertions
# --------------------------------------------------------------------------- #


def test_minimal_slide_command(tmp_path: Path) -> None:
    mgr = JobManager()
    job = _make_job(JobConfig(pipeline="slide"), tmp_path)
    cmd = mgr.build_command(job)
    assert cmd == [
        "uv",
        "run",
        "polyptych",
        "deck",  # slide -> deck subcommand
        str(tmp_path / "src" / "essay.md"),
        "--output-dir",
        str(tmp_path / "out"),
    ]


def test_full_flag_set_order(tmp_path: Path) -> None:
    """Every optional flag set; assert exact argv including flag ordering."""
    mgr = JobManager()
    cfg = JobConfig(
        pipeline="slide",
        imagePreset="gem-2k",
        pipelinePreset="fast",
        provider="openai",
        size="1536x1024",
        aspectRatio="16:9",
        quality="high",
        outputFormat="png",
        compression=80,
        imageModel="gpt-image-2.5-sunburst",
        style="prompts/style-transfer/anime/anime-dark.md",
    )
    job = _make_job(cfg, tmp_path)
    cmd = mgr.build_command(job)
    assert cmd == [
        "uv",
        "run",
        "polyptych",
        "deck",
        str(tmp_path / "src" / "essay.md"),
        "--output-dir",
        str(tmp_path / "out"),
        "--image-preset",
        "gem-2k",
        "--pipeline-preset",
        "fast",
        "--provider",
        "openai",
        "--size",
        "1536x1024",
        "--aspect-ratio",
        "16:9",
        "--quality",
        "high",
        "--output-format",
        "png",
        "--compression",
        "80",
        "--image-model",
        "gpt-image-2.5-sunburst",
        "--style",
        "prompts/style-transfer/anime/anime-dark.md",
    ]


def test_empty_and_none_values_omitted(tmp_path: Path) -> None:
    """None *and* empty-string values must not produce flags."""
    mgr = JobManager()
    cfg = JobConfig(pipeline="slide", style="", provider=None)
    cmd = mgr.build_command(_make_job(cfg, tmp_path))
    assert "--style" not in cmd
    assert "--provider" not in cmd


def test_compression_zero_is_emitted(tmp_path: Path) -> None:
    """0 is a meaningful compression value and must not be dropped as falsy."""
    mgr = JobManager()
    cfg = JobConfig(
        pipeline="infographic",
        outputFormat="webp",
        compression=0,
    )
    cmd = mgr.build_command(_make_job(cfg, tmp_path))
    assert "--compression" in cmd
    assert cmd[cmd.index("--compression") + 1] == "0"


# --------------------------------------------------------------------------- #
# Drift guard: build_command output must parse against the real CLI argparse
# --------------------------------------------------------------------------- #


class _CapturedParse(Exception):
    """Raised to abort cli.main() right after parse_args succeeds."""

    def __init__(self, namespace: argparse.Namespace):
        super().__init__("captured")
        self.namespace = namespace


def _parse_with_real_cli(argv: list[str]) -> argparse.Namespace:
    """Run build_command's argv through the actual ``polyptych`` argparse parser.

    The CLI builds its parser inline inside ``main()`` and immediately dispatches
    to a pipeline handler, so there's no factory to reuse. We patch
    ``ArgumentParser.parse_args`` to capture the namespace and raise before any
    handler runs. Unknown flags still make argparse call ``parser.error`` ->
    ``SystemExit`` *before* our capture fires, so flag drift surfaces as SystemExit.

    ``argv`` is the full build_command list; we strip the ``uv run polyptych``
    prefix because argparse only sees the subcommand and its flags.
    """
    import sys

    from polyptych import cli

    assert argv[:3] == ["uv", "run", "polyptych"]
    cli_argv = argv[3:]

    real_parse_args = argparse.ArgumentParser.parse_args

    def capturing_parse_args(self, args=None, namespace=None):  # noqa: ANN001
        ns = real_parse_args(self, args=args, namespace=namespace)
        # Only intercept the top-level parser invocation (has a `command` attr).
        if hasattr(ns, "command"):
            raise _CapturedParse(ns)
        return ns

    argparse.ArgumentParser.parse_args = capturing_parse_args
    old_argv = sys.argv
    sys.argv = ["polyptych", *cli_argv]
    try:
        cli.main()
        raise AssertionError("cli.main did not parse as expected")
    except _CapturedParse as captured:
        return captured.namespace
    finally:
        argparse.ArgumentParser.parse_args = real_parse_args
        sys.argv = old_argv


@pytest.mark.parametrize(
    "cfg",
    [
        JobConfig(pipeline="slide"),
        JobConfig(
            pipeline="slide",
            imagePreset="openai-low",
            provider="openai",
            size="1536x1024",
            quality="high",
            style="prompts/style-transfer/noir/vintage-editorial-noir.md",
        ),
        JobConfig(
            pipeline="slide",
            pipelinePreset="fast",
            aspectRatio="16:9",
            imageModel="some-model",
        ),
        JobConfig(
            pipeline="infographic",
            variants=4,
            outputFormat="jpeg",
            compression=50,
        ),
    ],
)
def test_build_command_parses_against_real_cli(cfg: JobConfig, tmp_path: Path) -> None:
    """Every representative config's argv must parse cleanly via the real CLI.

    This is the anti-drift contract: a flag the server emits that the CLI
    subparser doesn't define would make argparse exit non-zero (SystemExit),
    failing this test rather than only surfacing at runtime as a 500 from a
    dead subprocess.
    """
    mgr = JobManager()
    job = _make_job(cfg, tmp_path)
    argv = mgr.build_command(job)
    ns = _parse_with_real_cli(argv)

    # Sanity: the parsed subcommand matches the pipeline's subcommand mapping.
    from polyptych.server.options import subcommand_for

    assert ns.command == subcommand_for(cfg.pipeline)


def test_unknown_flag_would_be_rejected(tmp_path: Path) -> None:
    """Guard the guard: a bogus flag must make the real CLI parser SystemExit.

    If this didn't fail, the drift test above would be toothless.
    """
    with pytest.raises(SystemExit):
        _parse_with_real_cli(
            ["uv", "run", "polyptych", "deck", "x.md", "--definitely-not-a-flag", "1"]
        )
