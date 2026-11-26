---
id: TASK-15
title: Add a prompt-quality regression check for the slide and infographic pipelines
status: To Do
assignee: []
created_date: '2026-11-26T13:56:14Z'
updated_date: '2026-11-26T13:56:20Z'
labels:
  - testing
  - prompts
dependencies: []
references:
  - examples/scene.md
  - examples/about-polyptych-studio.md
  - prompts/tasks
priority: medium
type: feature
ordinal: 15000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Template edits under prompts/tasks/ have no regression signal. Unit tests mock the LLM and no test pins prompt wording, so a green suite says nothing about whether the text tasks still produce good plans and image prompts. TASK-10, TASK-11 and TASK-14 were all found by ad-hoc local runs on examples/scene.md, and TASK-14 closed with "not verified by a pipeline run". A fix to one template can silently break another, and a quality regression only shows up when someone happens to look. The templates also run on Gemini, OpenAI, xAI, Anthropic and Vertex, so a run authored by the local coding agent shows how one model reads them, not all of them. Wiring and API-shape breakage are out of scope: the mocked flow tests and TASK-1 cover those.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A fixed fixture set covers both pipelines on a fiction source (examples/scene.md) and an essay source (examples/about-polyptych-studio.md)
- [ ] #2 A checked-in rubric per pipeline lists criteria that can be judged from the task YAML and task 7 / i2 image prompts alone, without generating images
- [ ] #3 The rubric includes the defects already found: slide count fits a short source, a resolution slide appears only when the source resolves, no character names that the source lacks, task 7 secondary style follows the task 5 transition_rule, and fiction callouts survive from task 4 to task 7
- [ ] #4 Criteria that can be decided mechanically (schema validity, names absent from the source, callouts dropped between tasks) are checked by code; the rest are judged by an agent reviewer, and the report marks which is which
- [ ] #5 One documented command or skill runs the check and writes a per-criterion pass/fail report with evidence (file and quoted text) under generated/, never into tracked paths
- [ ] #6 The check runs in local mode (agent-authored YAML, zero API cost) and with at least one external text provider (gemini by default); it makes no image-generation calls
- [ ] #7 A baseline run against current main is recorded in the task notes, and each failing criterion is either fixed or filed as its own task
- [ ] #8 The Editing Prompt Templates section of CLAUDE.md points to this check as the way to verify a template change
<!-- AC:END -->
