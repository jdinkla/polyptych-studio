"""Tests for the task4 ``callout`` field.

The task4 template routes passages that task2 marks ``suggested_usage:
"callout"`` into a ``callout`` field. Without that field on
``SlideAllocation`` the value was dropped on load, so task6 never saw it and
task7 never rendered it. These tests pin the field from task4 YAML through
the task6 user prompt.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from polyptych.cross_validate import cross_validate_slide
from polyptych.models import QuoteContent, Task4Output
from polyptych.pipeline_config import TASK_OUTPUT_FILES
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

TASK4_YAML_WITH_CALLOUT = """\
allocations:
  - slide_number: 1
    headline:
      text: "A Name from the Past"
      source: "dramatized"
      source_paragraph: 2
    body_text:
      summary: "She stood in the doorway, rain dripping from her coat."
      source_paragraphs: [1, 2]
    quote: null
    callout:
      text: "The name dropped onto my desk like a dead moth."
      source_paragraph: 2
    key_metaphor: null
    scene_beat_id: "sb_001"
    labels: null
"""

CALLOUT_TEXT = "The name dropped onto my desk like a dead moth."


class TestCalloutLoads:
    def test_task4_yaml_with_callout_keeps_it(self) -> None:
        task4 = Task4Output.model_validate(yaml.safe_load(TASK4_YAML_WITH_CALLOUT))
        callout = task4.allocations[0].callout
        assert callout is not None
        assert callout.text == CALLOUT_TEXT
        assert callout.source_paragraph == 2

    def test_callout_survives_yaml_round_trip(self) -> None:
        task4 = Task4Output.model_validate(yaml.safe_load(TASK4_YAML_WITH_CALLOUT))
        reloaded = Task4Output.model_validate(
            yaml.safe_load(yaml.safe_dump(task4.model_dump(), sort_keys=False))
        )
        assert reloaded.allocations[0].callout == task4.allocations[0].callout

    def test_task4_yaml_without_callout_defaults_to_none(self) -> None:
        legacy = make_task4_output(slide_count=1).model_dump()
        legacy["allocations"][0].pop("callout", None)
        task4 = Task4Output.model_validate(legacy)
        assert task4.allocations[0].callout is None


class TestCalloutFlowsDownstream:
    SOURCE = "\n\n".join(f"Paragraph {i} has six words here." for i in range(1, 4))

    def test_run_task_04_post_processing_keeps_callout(
        self, mock_client: MockTextClient
    ) -> None:
        llm_output = make_task4_output(slide_count=1)
        llm_output.allocations[0].callout = QuoteContent(
            text=CALLOUT_TEXT, source_paragraph=1
        )
        mock_client.register_structured("task4", llm_output)

        result = run_task_04(
            source_essay=self.SOURCE,
            task1_output=make_task1_output(),
            task2_output=make_task2_output(),
            task3_output=make_task3_output(slide_count=1),
            client=mock_client,
            model="test-model",
        )

        assert result.allocations[0].callout is not None
        assert result.allocations[0].callout.text == CALLOUT_TEXT

    def test_task6_user_prompt_carries_task4_callout(
        self, mock_client: MockTextClient
    ) -> None:
        task4 = make_task4_output(slide_count=1)
        task4.allocations[0].callout = QuoteContent(
            text=CALLOUT_TEXT, source_paragraph=1
        )
        mock_client.register_structured("task6", make_task6_output(slide_count=1))

        run_task_06(
            task1_output=make_task1_output(),
            task2_output=make_task2_output(),
            task3_output=make_task3_output(slide_count=1),
            task4_output=task4,
            task5_output=make_task5_output(),
            client=mock_client,
            model="test-model",
        )

        prompt = mock_client.last_call("task6")["prompt"]
        assert "callout:" in prompt
        assert CALLOUT_TEXT in prompt


class TestCalloutParagraphCheck:
    def test_out_of_range_callout_paragraph_is_error(self, tmp_path: Path) -> None:
        (tmp_path / "source.md").write_text(
            "\n\n".join(f"Paragraph {i} text." for i in range(1, 6))
        )
        task4 = make_task4_output(slide_count=3)
        task4.allocations[0].callout = QuoteContent(
            text=CALLOUT_TEXT, source_paragraph=42
        )
        for name, model in (("task2", make_task2_output()), ("task4", task4)):
            (tmp_path / TASK_OUTPUT_FILES[name]).write_text(
                yaml.safe_dump(model.model_dump(), sort_keys=False)
            )

        findings = cross_validate_slide(tmp_path)

        errors = [f for f in findings if f.check == "paragraph_out_of_range"]
        assert len(errors) == 1
        assert "slide 1 callout" in errors[0].message
        assert "42" in errors[0].message


def test_task4_callout_given_as_plain_string_is_accepted() -> None:
    data = yaml.safe_load(TASK4_YAML_WITH_CALLOUT)
    data["allocations"][0]["callout"] = "Some people don't know a joke."

    output = Task4Output.model_validate(data)

    assert output.allocations[0].callout == QuoteContent(
        text="Some people don't know a joke."
    )
