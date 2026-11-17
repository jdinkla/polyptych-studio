---
id: TASK-13
title: Audit and correct the agent skills
status: Done
assignee: []
created_date: '2026-11-17T09:51:00Z'
labels:
  - prompts
dependencies: []
type: docs
ordinal: 13000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The skills under .claude/skills carried stale paths, presets and commands, and pressure wording.
<!-- SECTION:DESCRIPTION:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
12 of 13 skills corrected against the code. Main findings: regeneration commands in review-regen, trace-prompt and run-pipeline kept the old images because the image stage skips existing files (now move-aside or --force); run-local-task lists the fields the CLI fills in after the model answers (word_count, original_text_start, compression_applied) and saves before validating; openai-low is the default preset; models.py paths corrected. Judgement calls: run-pipeline accepts 'slide' for 'deck'; infographic + openai maps to openai-low. Commit 4cc05db. Skills not yet exercised by a fresh local run.
<!-- SECTION:FINAL_SUMMARY:END -->
