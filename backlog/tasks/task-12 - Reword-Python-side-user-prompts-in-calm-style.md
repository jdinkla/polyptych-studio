---
id: TASK-12
title: Reword Python-side user prompts in calm style
status: Done
assignee: []
created_date: '2026-11-17T09:51:00Z'
labels:
  - prompts
dependencies: []
type: chore
ordinal: 12000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The user prompts built in Python (task 7, task 1 genre override) still used IMPORTANT / MUST / HARD RULE, and the task 7 dark/light alternation line pulled against dark style presets.
<!-- SECTION:DESCRIPTION:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Task 7 batch and single-slide prompts, the style-preset wrapper and the character-canon block reworded with reasons; tonal variation now stays inside the range the preset and design system set; the visuals-only block no longer contradicts the negative_prompts rule. Task 1 genre override reworded. Commits 77a40e2, 5224d2c. just test and just lint pass; output quality not verified by a run. Left as is: 'Respond ONLY with valid JSON' in the anthropic/xai provider fallbacks.
<!-- SECTION:FINAL_SUMMARY:END -->
