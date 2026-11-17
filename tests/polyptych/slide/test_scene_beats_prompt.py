"""Tests for task2 scene beats in the task4 and task6 user prompts.

Both templates tell the model to map fiction slides from task2's
``scene_beats``; the beats have to be in the user prompt for that to work.
Non-fiction task2 outputs carry no scene beats, and their prompts stay as
they were.
"""

from __future__ import annotations

from polyptych.models import SceneBeat
from polyptych.tasks import run_task_04, run_task_06

from ..mock_client import MockTextClient
from .factories import (
    make_task1_output,
    make_task2_output,
    make_task3_output,
    make_task4_output,
    make_task5_output,
    make_task6_output,
)

SOURCE = "\n\n".join(f"Paragraph {i} of the story." for i in range(1, 4))


def _beat() -> SceneBeat:
    return SceneBeat(
        beat_id="sb_001",
        scene_description="Mina enters the detective's office",
        characters_present=["Mina Harker", "Mallory"],
        location="Mallory's shabby office",
        story_function="hook",
        key_dialogue="'Van Helsing?'",
        source_paragraphs=[1, 2],
    )


def _task4_prompt(mock_client: MockTextClient, task2) -> str:
    mock_client.register_structured("task4", make_task4_output(slide_count=1))
    run_task_04(
        source_essay=SOURCE,
        task1_output=make_task1_output(),
        task2_output=task2,
        task3_output=make_task3_output(slide_count=1),
        client=mock_client,
        model="test-model",
    )
    return mock_client.last_call("task4")["prompt"]


def _task6_prompt(mock_client: MockTextClient, task2) -> str:
    mock_client.register_structured("task6", make_task6_output(slide_count=1))
    run_task_06(
        task1_output=make_task1_output(),
        task2_output=task2,
        task3_output=make_task3_output(slide_count=1),
        task4_output=make_task4_output(slide_count=1),
        task5_output=make_task5_output(),
        client=mock_client,
        model="test-model",
    )
    return mock_client.last_call("task6")["prompt"]


class TestTask4SceneBeats:
    def test_fiction_prompt_lists_scene_beats(
        self, mock_client: MockTextClient
    ) -> None:
        prompt = _task4_prompt(mock_client, make_task2_output(scene_beats=[_beat()]))
        analysis = prompt.split("## Source Analysis (from Task 2)", 1)[1]
        assert "scene_beats:" in analysis
        assert "beat_id: sb_001" in analysis
        assert "Mina enters the detective's office" in analysis
        assert "Mallory's shabby office" in analysis

    def test_non_fiction_prompt_has_no_scene_beats(
        self, mock_client: MockTextClient
    ) -> None:
        prompt = _task4_prompt(mock_client, make_task2_output())
        assert "scene_beats" not in prompt


class TestTask6SceneBeats:
    def test_fiction_prompt_lists_scene_beats(
        self, mock_client: MockTextClient
    ) -> None:
        prompt = _task6_prompt(mock_client, make_task2_output(scene_beats=[_beat()]))
        analysis = prompt.split("## Source Analysis (from Task 2)", 1)[1]
        assert "scene_beats:" in analysis
        assert "beat_id: sb_001" in analysis
        assert "story_function: hook" in analysis

    def test_non_fiction_prompt_has_no_scene_beats(
        self, mock_client: MockTextClient
    ) -> None:
        prompt = _task6_prompt(mock_client, make_task2_output())
        assert "scene_beats" not in prompt
