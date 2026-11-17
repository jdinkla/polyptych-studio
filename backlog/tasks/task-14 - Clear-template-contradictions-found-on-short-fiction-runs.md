---
id: TASK-14
title: Clear template contradictions found on short fiction runs
status: Done
assignee: []
created_date: '2026-11-17T09:51:00Z'
labels:
  - prompts
dependencies: []
type: bug
ordinal: 14000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Two local runs on examples/scene.md found defects in the task templates: slide-count rules that do not fit short sources, a forced resolution slide, task 5 and task 7 disagreeing on the secondary style, a task 5 example without visual_style, examples with character names the source lacks, a task 1 instruction without a schema field, and a fiction section in the essay task 6 template that fiction runs never load.
<!-- SECTION:DESCRIPTION:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Task 3 gets a precedence order for formulas and bounds; short sources get a title slide plus one per beat; resolution slide only when the source resolves. Task 7 follows task 5's transition_rule for the secondary style (task 7 was the wrong side). Task 5 example has visual_style. Fiction examples use The Client / The Detective and the scene's real lines. Task 1 reports doubt in confidence. Dead fiction section removed from the essay task 6 template. Commits 09d4dbe, bf17bb3. just test and just lint pass; not verified by a pipeline run.
<!-- SECTION:FINAL_SUMMARY:END -->
