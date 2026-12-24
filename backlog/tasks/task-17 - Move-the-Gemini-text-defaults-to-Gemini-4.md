---
id: TASK-17
title: Move the Gemini text defaults to Gemini 4
status: In Progress
assignee:
  - '@claude'
created_date: '2026-12-24T11:22:17Z'
labels: []
dependencies: []
priority: high
type: feature
ordinal: 17000
workflow_history:
  - at: '2026-12-24T11:22:19Z'
    status: In Progress
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
gemini-3.8-flash doubles in price on 2027-01-01 (from $0.75/$3.75 to $1.50/$7.50 per 1M tokens), which makes it cost the same as its newer successor gemini-helium. The thinking tier still runs on a preview model, gemini-3.1-pro-preview.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Gemini 4 models and gemini-helium receive a thinking level per tier, covered by request tests
- [ ] #2 The slide and infographic pipelines complete their text tasks live on the new Gemini defaults
- [ ] #3 Quality, tokens, cost and duration of old and new defaults are compared on the same source
- [ ] #4 model_config.yaml, docs and changelog name the new defaults
- [ ] #5 Vertex defaults change only if the models are verified there
<!-- AC:END -->
