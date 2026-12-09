---
id: TASK-16
title: >-
  Infographic: portrait design fails I2 validation and ignores the run's aspect
  ratio
status: Done
assignee:
  - '@claude'
created_date: '2026-12-09T15:39:55Z'
updated_date: '2026-12-09T15:44:21Z'
labels: []
dependencies: []
priority: high
type: bug
ordinal: 16000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Found on 2026-12-09 in a live run with --text-provider openai (gpt-6.2-astra / gpt-6.2-sol): I1 chose orientation portrait, and I2 then failed validation in 4 of 4 attempts (aspect_ratio '9:16' rejected, or the field omitted). Cause: prompts/tasks/task-i2-prompts.md tells the model to write portrait as '9:16', but GenerationNotes.aspect_ratio only allows 16:9, 4:3 and 1:1. The OpenAI provider sends the schema with strict false, so the model follows the prompt. Second defect behind it: I1 picks the orientation freely and never learns the run's aspect ratio, while the image step always renders at the run's aspect ratio (default 16:9). A portrait design is therefore rendered landscape. The CLI offers 3:4 and 9:16 for infographics.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 An infographic run whose aspect ratio is 9:16 or 3:4 passes I2 validation
- [x] #2 I1 and I2 are told the run's aspect ratio, and the design orientation follows it
- [x] #3 The aspect ratio recorded in I2's generation notes equals the run's aspect ratio
- [x] #4 A live infographic run with --text-provider openai completes I0 to I2 on sources/7_v2.md
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Widen GenerationNotes.aspect_ratio to the CLI choices (add 3:4 and 9:16).
2. Pass the run aspect ratio into I1 and I2; the prompts state it and the orientation derived from it.
3. Set I1 orientation and I2 generation_notes.aspect_ratio from the run value in code (also after refine), so the record matches what is rendered.
4. Correct the aspect_ratio line in prompts/tasks/task-i2-prompts.md.
5. Unit tests, then the live OpenAI run through the private repo with an editable override.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Verified: 714 unit tests, ruff and pyright pass. Live with --text-provider openai --text-fallback openai --skip-images on sources/7_v2.md from the private repo: default run gives landscape / 16:9, --aspect-ratio 9:16 gives portrait / 9:16; both complete I0 to I2.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
GenerationNotes.aspect_ratio accepts all CLI choices (adds 3:4, 9:16). run_task_i1 and run_task_i2 take the run's aspect ratio, state it in the prompt, and set orientation and generation_notes.aspect_ratio from it in code (also after a refine pass). The I2 prompt template no longer contradicts the schema. New parameters default to None, so polyptych.ext callers are unaffected. Not released; the private repo gets the fix with the next polyptych release. Resuming with --from i2 on an older portrait I1 design now writes prompts for the run's ratio, not the stored orientation.
<!-- SECTION:FINAL_SUMMARY:END -->
