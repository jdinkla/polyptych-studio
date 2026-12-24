---
id: TASK-17
title: Move the Gemini text defaults to Gemini 4
status: Done
assignee:
  - '@claude'
created_date: '2026-12-24T11:22:17Z'
updated_date: '2026-12-24T12:01:11Z'
field_updated_at:
  content: '2026-12-24T12:01:11.005Z'
  status: '2026-12-24T12:01:11.005Z'
labels: []
dependencies: []
priority: high
type: feature
ordinal: 17000
workflow_history:
  - at: '2026-12-24T11:22:19Z'
    status: In Progress
  - at: '2026-12-24T11:28:03Z'
    checked: {ac: [1, 2, 3]}
  - at: '2026-12-24T12:01:10Z'
    checked: {ac: [4, 5]}
  - at: '2026-12-24T12:01:11Z'
    from: In Progress
    status: Done
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
gemini-3.8-flash doubles in price on 2027-01-01 (from $0.75/$3.75 to $1.50/$7.50 per 1M tokens), which makes it cost the same as its newer successor gemini-helium. The thinking tier still runs on a preview model, gemini-3.1-pro-preview.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Gemini 4 models and gemini-helium receive a thinking level per tier, covered by request tests
- [x] #2 The slide and infographic pipelines complete their text tasks live on the new Gemini defaults
- [x] #3 Quality, tokens, cost and duration of old and new defaults are compared on the same source
- [x] #4 model_config.yaml, docs and changelog name the new defaults
- [x] #5 Vertex defaults change only if the models are verified there
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Compared on examples/about-polyptych-studio.md, one run each, text tasks only, all outputs valid. Text cost for infographic / 12-slide deck: old (3.8-flash + 3.1-pro-preview) USD 0.115 / 0.312, at 2027 prices 0.128 / 0.372; helium for both tiers 0.133 / 0.428; helium + 4-neon 0.244 / 0.665. Sum of call durations: 71 / 175 s, 61 / 145 s, 108 / 235 s. Gemini 4 covers more of the source, but its infographic prompts are about twice as long and gave some garbled small labels at openai-low. Vertex could not be tested (no project or ADC configured).

Correction: the garbled labels noted above came from the test setup. The prompts were written without a quality tier (dense text allowed) and then rendered at low. With --image-preset openai-low for the whole run, gemini-helium cut the in-image text from 69 strings / 202 words to 43 strings / about 83 words, and four images from two sources had no garbled labels. The existing tier rule in task-i2-prompts.md works; no prompt change made. The dense prompt rendered at openai-high had one garbled label and some invented slogans.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
gemini-helium is the Gemini default for both tiers; Gemini 4 and Helium get thinking level high or low per tier. 738 tests, ruff and pyright pass. Both pipelines ran live: slide text tasks once, infographic three times, including five rendered images. Vertex keeps its models (untested there). Not released.
<!-- SECTION:FINAL_SUMMARY:END -->
