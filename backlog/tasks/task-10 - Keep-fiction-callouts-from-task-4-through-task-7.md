---
id: TASK-10
title: Keep fiction callouts from task 4 through task 7
status: Done
assignee: []
created_date: '2026-11-17T09:50:00Z'
labels:
  - prompts
dependencies: []
type: bug
ordinal: 10000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The task 4 template routed pull-quotes into a callout field that SlideAllocation did not have, so the value was dropped on load; the fiction task 6 template had no callout either. Decision (user, 2026-11-17): add the field rather than remove the routing.
<!-- SECTION:DESCRIPTION:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
SlideAllocation.callout added (same shape as quote, plain string also accepted); both task 6 templates take the callout from the task 4 allocation; cross-validation checks its paragraph reference and warns above 25 words; task 7 strips wrapping quotation marks. Commits 10c0055, 0d9ed72, 58483cc. Verified by new tests in tests/polyptych/slide/test_callout_allocation.py, test_task7_assembly.py, test_cross_validate.py; just test and just lint pass. Not verified by a pipeline run.
<!-- SECTION:FINAL_SUMMARY:END -->
