---
id: TASK-15
title: >-
  Add an eval for the text side of the slide and infographic pipelines (prompt
  and model changes)
status: In Progress
assignee: []
created_date: '2026-11-26T13:56:14Z'
updated_date: '2026-12-24T13:07:38Z'
field_updated_at:
  status: '2026-12-24T12:35:22.997Z'
  content: '2026-12-24T13:07:38.439Z'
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
workflow_history:
  - at: '2026-12-24T12:35:22Z'
    from: To Do
    status: In Progress
  - at: '2026-12-24T12:41:50Z'
    checked: {ac: [2, 4, 5, 7, 8]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Template edits under prompts/tasks/ have no regression signal. Unit tests mock the LLM and no test pins prompt wording, so a green suite says nothing about whether the text tasks still produce good plans and image prompts. TASK-10, TASK-11 and TASK-14 were all found by ad-hoc local runs on examples/scene.md, and TASK-14 closed with "not verified by a pipeline run". A fix to one template can silently break another, and a quality regression only shows up when someone happens to look. The templates also run on Gemini, OpenAI, xAI, Anthropic and Vertex, so a run authored by the local coding agent shows how one model reads them, not all of them. Wiring and API-shape breakage are out of scope: the mocked flow tests and TASK-1 cover those.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A fixed fixture set covers both pipelines on a fiction source (examples/scene.md) and an essay source (examples/about-polyptych-studio.md)
- [x] #2 A checked-in rubric per pipeline lists criteria that can be judged from the task YAML and task 7 / i2 image prompts alone, without generating images
- [ ] #3 The rubric includes the defects already found: slide count fits a short source, a resolution slide appears only when the source resolves, no character names that the source lacks, task 7 secondary style follows the task 5 transition_rule, and fiction callouts survive from task 4 to task 7
- [x] #4 Criteria that can be decided mechanically (schema validity, names absent from the source, callouts dropped between tasks) are checked by code; the rest are judged by an agent reviewer, and the report marks which is which
- [x] #5 One documented command or skill runs the check and writes a per-criterion pass/fail report with evidence (file and quoted text) under generated/, never into tracked paths
- [ ] #6 A baseline run against current main is recorded in the task notes, and each failing criterion is either fixed or filed as its own task
- [x] #7 The Editing Prompt Templates section of CLAUDE.md points to this check as the way to verify a template change
- [x] #8 The eval runs in local mode only (Claude subagents author the YAML); it calls no external text provider and makes no image-generation calls
- [ ] #9 Two Claude models can be compared on the same text: outputs are blinded, judged in both orders, and the user makes the final creativity pick
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Texts in examples/: the-ferry-that-came-back.md (new, invented facts and figures), montaigne-of-liars.md, scene.md (exists)
2. Answer key per text in evals/keys/ (facts, traps, absent names)
3. scripts/eval_models.py: mechanical checks and blinded pairs for the judge
4. Skill eval-models: generate with fixed-model subagents, check, judge blind, report under generated/eval/
5. Verify with one strong and one weak Claude model on the ferry text
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Scope decided on 2026-12-24: the same eval covers prompt changes (model fixed) and model changes (prompts fixed). It runs in local mode only: Claude subagents write the task YAML and no external text provider is called. Infographic and slide only; other pipelines get a text and a key when they are ported or run.

Eval built (skill eval-models, scripts/eval_models.py, evals/keys/). Verified on 2026-12-24 with the infographic on the ferry text, one run each: claude-opus-5-6 has 8 of 8 core facts in all three image prompts, claude-haiku-5-5 has 1 of 8, and the creative pick was opus in both orders. Open: AC1 uses montaigne-of-liars.md instead of about-polyptych-studio.md and has no slide run yet; AC3 lacks a check for the task 5 transition_rule; AC6 has no slide baseline; AC9 waits for the user's own pick.

Four models compared on 2026-12-24 (infographic, ferry text, one run each): claude-opus-5-6, claude-fable-5-2, claude-sonnet-5-6, claude-haiku-5-5, in this order. Opus and Fable are level on core facts (7-8 and 8 of 8); Opus wins the creative pick in both orders, but the judge is Opus. Sonnet 3-6 of 8, Haiku 0-1 of 8 with one misleading variant.

Deck run on 2026-12-24 (montaigne-of-liars, one run each, all 10 of 10 mechanical checks): claude-opus-5-6 has 12 of 12 facts, claude-sonnet-5-6 11, claude-fable-5-2 9, claude-haiku-5-5 9 with one trap and two other errors. Creative picks, same in both orders: opus over sonnet, opus over fable, sonnet over haiku. The judge now checks the transition_rule; all four decks follow it. Open: AC1 and AC6 have no slide run on scene.md; AC3 has no check for a resolution slide on a source without a conclusion (opus and haiku added one, and task 3 is ambiguous for essays); AC9 waits for the user's own pick.

Decision on 2026-12-24: a deck from a non-fiction source without a conclusion may add a closing slide built only from the source's own material; fiction ends where the source ends. Task 3 template and the montaigne-of-liars key (trap T6) say so. This settles the resolution-slide question under AC3 for essays; for fiction the scene.md key covers it (T1).
<!-- SECTION:NOTES:END -->
