---
id: TASK-18
title: Raise the pixbridge floor above 0.2.4 and check the OpenAI output sizes
status: To Do
assignee: []
created_date: '2026-12-24T12:11:34Z'
labels:
  - images
dependencies: []
references:
  - TASK-5
priority: medium
type: chore
ordinal: 18000
workflow_history:
  - at: '2026-12-24T12:11:36Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
uv.lock still holds pixbridge 0.2.4. From 0.2.5 on an explicit OpenAI `size` wins over the aspect ratio; in 0.2.4 the aspect-ratio size replaced it. The upgrade can therefore change what the `openai-*` presets generate. One observation does not fit that: on the 0.2.4 lock `openai-low` was seen producing 1536x1024, so check the real size before and after. The upgrade is also needed to drop gpt-image-2, which OpenAI shuts down on 2027-02-10; CLAUDE.md and docs/reference/cli-reference.md still tell users to pass `--image-model gpt-image-2`. TASK-5 covers the size versus aspect-ratio rule itself.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 pyproject.toml and uv.lock use the current pixbridge release
- [ ] #2 The pixel size of an `openai-low` image before and after the upgrade is recorded in the task notes
- [ ] #3 The docs no longer recommend `gpt-image-2` once the locked pixbridge has dropped it
- [ ] #4 `just test` passes
<!-- AC:END -->
