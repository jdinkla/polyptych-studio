---
id: TASK-19
title: Move the x_gemini image slot off the deprecated gemini-3.1-flash-image
status: To Do
assignee: []
created_date: '2026-12-24T12:11:36Z'
labels:
  - images
dependencies: []
priority: low
type: chore
ordinal: 19000
workflow_history:
  - at: '2026-12-24T12:11:38Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Google lists `gemini-3.1-flash-image` as deprecated, without a shutdown date (as of 2026-12-24). It is the `x_gemini` entry in image_model_config.yaml. The provider docs name `gemini-nano-banana-2.1` as the successor, on Vertex too; that has not been tried live.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A live image call with the successor model works
- [ ] #2 `x_gemini` in image_model_config.yaml names the successor, or the slot is removed if nothing uses it
- [ ] #3 `just test` passes
<!-- AC:END -->
