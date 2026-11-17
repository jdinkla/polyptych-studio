---
id: TASK-11
title: Pass fiction scene beats to tasks 4 and 6
status: Done
assignee: []
created_date: '2026-11-17T09:51:00Z'
labels:
  - prompts
dependencies: []
type: bug
ordinal: 11000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The task 4 and task 6 templates told the model to map from Task 2 scene_beats, which the user prompts never contained. Task 6 also received no source text.
<!-- SECTION:DESCRIPTION:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
task_04_content.py and task_06_slides.py add scene_beats to the source-analysis block when present; non-fiction prompts unchanged. Task 6 still gets no source text: the allocation and the beats cover what the templates ask for, and three template sentences that assumed the source were reworded. Commit b3a1708. Verified by tests/polyptych/slide/test_scene_beats_prompt.py; not verified by a pipeline run.
<!-- SECTION:FINAL_SUMMARY:END -->
