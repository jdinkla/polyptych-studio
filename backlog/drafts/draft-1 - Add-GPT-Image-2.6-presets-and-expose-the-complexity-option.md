---
id: DRAFT-1
title: Add GPT Image 2.6 presets and expose the complexity option
status: Draft
assignee: []
created_date: '2026-12-24T12:11:39Z'
updated_date: '2026-12-25T18:26:29Z'
labels: []
dependencies: []
references:
  - https://developers.openai.com/api/docs/guides/image-generation
  - https://developers.openai.com/api/docs/pricing
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
pixbridge supports GPT Image 2.6 Flare and Sunburst and their `complexity` option; polyptych has no presets for them and does not pass the option through. Needs a newer pixbridge than the locked 0.2.4 (TASK-18).

Status on 2026-12-25: stay on `gpt-image-2.5-sunburst`. We mostly render at `low`, where 2.6 costs about four times as much. 2.6 becomes interesting at `high` and above, where both cost the same; the open question is whether it renders dense infographics better there. Not compared yet.

Output price per image at 1536x1024, without input tokens (OpenAI image guide, read 2026-12-25):

| Quality | 2.5 Sunburst | 2.6 Sunburst |
|---|---|---|
| low | $0.00474 (158 tokens) | $0.01992 (664 tokens) |
| medium | $0.01029 (343) | $0.03396 (1,132) |
| high | $0.04116 (1,372) | $0.04116 (1,372) |
| xhigh | $0.07377 (2,459) | $0.07377 (2,459) |
| max | $0.16464 (5,488) | $0.16464 (5,488) |

Token prices are the same for both: $30 per 1M image output tokens, $8 image input, $5 text input. The guide has no figures for 2048x1152.

What 2.6 adds:
- `complexity` (`low`, `medium`, `high`; default `high`): how much the model plans before rendering. OpenAI says higher helps with dense text and complex layouts but can add latency. No separate fee; whether it changes the token count is not documented.
- SVG and animated GIF output, documented for 2.6 only.

Batch (half price) is supported for 2.5. For 2.6 the model page says no while the pricing page lists Batch prices.

OpenAI recommends 2.6 for new integrations, publishes no quality comparison with 2.5, and lists no shutdown date for 2.5.
<!-- SECTION:DESCRIPTION:END -->
