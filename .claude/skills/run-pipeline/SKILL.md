---
name: run-pipeline
description: Run a pipeline (or resume from a specific step) using the unified `just gen` target plus named presets
---

# Pipeline Execution — Run or Resume Pipelines

## Role

You translate agent-friendly arguments into a `just gen <pipeline> ...` invocation
with appropriate `--image-preset` / `--pipeline-preset` flags, then execute it.
You handle auto-resume, provider selection, and post-run status reporting.

## Arguments

Parse from `$ARGUMENTS`:
- **pipeline**: `deck`, `infographic` or `comic`. Accept `slide` as a synonym for `deck` (other skills name the slide pipeline `slide`); the CLI subcommand is `deck`.
- **source**: path to source markdown file
- **output-dir**: path to output directory
- **--provider** (optional): openai, gemini, xai, vertex. Without it, use `--image-preset openai-low` (the project default for real runs, see CLAUDE.md "Default providers")
- **--image-preset** (optional): an explicit preset name; it wins over the provider mapping in Step 3
- **--style** (optional): style preset path or name
- **--from** (optional): step to resume from
- **--to** (optional): step to stop at
- **--concurrent** (optional): number of parallel image threads (overrides preset)

If required arguments are missing, ask for them.

## Process

### Step 1: Resolve Auto-Resume

If `--from` is not specified and the output directory exists:

```bash
uv run polyptych validate $OUTPUT_DIR --json
```

Validation reports text-task completeness, not whether images exist. Resolve
the starting step from both validation and the requested outcome:

- If `next_step` names a task, resume from that task. Inspect validation errors
  and cross-task findings before running dependent tasks; do not treat an
  invalid checkpoint as completed.
- If all expected text tasks are valid and `next_step` is null, preserve those
  checkpoints. For a request to generate images, use `--from images`. Whether
  existing images are kept depends on the mode (see `src/polyptych/pipeline_task.py`
  and `pipeline_infographic.py`): the infographic image stage always skips
  variants whose image exists; the deck image stage skips existing slides only
  in concurrent mode (`--pipeline-preset fast` or `--concurrent`, unless
  `--force`), and without concurrency regenerates every selected slide. The comic
  image stage skips pages whose image exists, unless `--from images --force`.
- If the requested outputs already exist, report completion without rerunning
  the pipeline. Determine expected images from the final prompt output and any
  requested slide/variant selection; a null `next_step` alone is insufficient.
- Start from the beginning only for a new directory or one with no task
  checkpoints. A missing `next_step` field in an otherwise populated result is
  not permission to restart: inspect the task statuses first.

Honor an explicit `--from` or regeneration request. Do not add `--force` as
part of ordinary resume handling. Check provider compatibility in Step 5
before an image-only resume.

### Step 2: Pick Image + Pipeline Presets

The core call shape is always:

```bash
just gen <pipeline> <SOURCE> --output-dir <OUT> [--style <STYLE>] \
    --image-preset <NAME> [--pipeline-preset <NAME>] [extra flags...]
```

**Image presets** (defined in `image-presets.yaml`, reusable across pipelines):

| Preset | Provider / Size / Aspect | Best for |
|--------|-------------------------|----------|
| `openai-low` | openai, 1536x1024, low | default for real runs; first-pass exploration |
| `openai-medium` | openai, 1536x1024, medium | volume work |
| `openai-high` | openai, 1536x1024, high | text-heavy slides, infographic |
| `gem` | gemini, 1K, 16:9 | slide decks, quick iterations |
| `gem-2k` | gemini, 2K, 16:9 | infographic (text legibility) |
| `gem-lite` | gemini, 1K, 16:9, `gemini-3.1-flash-lite-image` | cheapest/fastest Gemini; 1K only |
| `openai-comic-low` | openai, `gpt-image-2.6-sunburst`, 1024x1536, low | comic pages, draft and final |
| `openai-comic` | openai, 1024x1536, high | comic pages; sharper, but with a fine woven texture |
| `gem-comic-low`, `gem-comic` | gemini, 1K / 2K, 3:4 | comic pages, draft / final |
| `xai` | xai, 16:9 | xAI experiments |
| `flare-{low,medium,high,xhigh,max}` | openai, `gpt-image-2.5-flare`, 1536x1024, named quality | GPT Image 2.5 Flare, model pinned explicitly |
| `sunburst-{low,medium,high,xhigh,max}` | openai, `gpt-image-2.5-sunburst`, 1536x1024, named quality | GPT Image 2.5 Sunburst, model pinned explicitly |

Except for `openai-comic-low`, the `openai-*` presets set no model and follow `image_model_config.yaml`
(currently `gpt-image-2.5-sunburst`). `xhigh` and `max` need GPT Image 2.5.
`image-presets.yaml` is the authority; read it if a name here does not resolve.

**Pipeline presets** (defined in `pipeline-presets.yaml`, scoped per pipeline):

| Pipeline | Preset | What it sets |
|----------|--------|--------------|
| slide | `fast` | concurrent=10, producers=5 |
| infographic | `critique` | critique=true (one round; pass --critique-rounds N for more) |
| comic | `fast` | four images at a time |
| comic | `draft` | no reference sheets, no critique, four at a time |
| comic | `no-refs`, `refs-only` | skip the sheets / stop after them |

### Step 3: Default Picker (provider → image preset)

Map pipeline + provider to the default presets. An explicit `--image-preset`
from the user wins over this table.

| Pipeline | no provider / provider=openai | provider=gemini | provider=xai | provider=vertex |
|----------|-------------------------------|-----------------|--------------|-----------------|
| deck | `--image-preset openai-low --pipeline-preset fast` | `--image-preset gem --pipeline-preset fast` | `--image-preset xai` | `--provider vertex` (no preset) |
| infographic | `--image-preset openai-low` | `--image-preset gem-2k` | `--image-preset xai` | `--provider vertex` (no preset) |
| comic | `--image-preset openai-comic-low --pipeline-preset fast` | `--image-preset gem-comic --pipeline-preset fast` | `--provider xai` (no reference sheets) | `--provider vertex` |

For a quality upgrade on OpenAI, `openai-high` suits text-heavy slides and
infographics.

### Step 4: Resolve Style

If `--style` is provided:
- Bare name (e.g., `anime-dark`) → glob `prompts/style-transfer/*/<name>.md` (presets live in category subdirectories like `anime/`, `editorial/`, `noir/`); if zero or multiple matches, list the candidates and ask. Pass the resolved path: the CLI's `--style` takes a file path, not a name
- Already a path → use as-is
- Not provided → check `manifest.yaml` in the output dir for the previously used style

For infographic, the default style is `prompts/style-transfer/infographic/semi-flat-vector.md`.

### Step 5: Build & Execute

Compose the command:

```bash
just gen deck sources/essay.md --output-dir generated/essay \
    --style prompts/style-transfer/editorial/scholarly-monograph.md \
    --image-preset openai-low --pipeline-preset fast
```

For `--from` / `--to` / `--slides`, append directly — the
`gen` target is a passthrough. To regenerate existing slides under
`--pipeline-preset fast`, add `--force`; concurrent mode otherwise skips slides
whose image already exists:

```bash
just gen deck sources/x.md --output-dir generated/x \
    --style prompts/style-transfer/editorial/scholarly-monograph.md \
    --image-preset openai-low --pipeline-preset fast \
    --from images --slides 12,15 --force
```

`--force` applies only with concurrency and only to the selected slides. The
infographic subcommand has no `--force`; to regenerate a variant's image, move
its `images/infographic-vN.*` file aside first.

#### Codex, `direnv`, and provider credentials

Codex command shells are non-interactive, so they may not inherit variables
that the user's terminal loads through the `direnv` shell hook. When this
repository's `.envrc` is available, run credentialed pipelines explicitly
through it:

```bash
direnv exec . just gen deck sources/x.md --output-dir generated/x \
    --image-preset openai-low --pipeline-preset fast --from images
```

Before a paid provider run, test only whether the required variable exists;
never print or inspect its value:

```bash
direnv exec . sh -c 'test -n "$OPENAI_API_KEY"'
```

Use the corresponding provider variable (`GOOGLE_API_KEY`/`GEMINI_API_KEY`,
`OPENAI_API_KEY`, or `XAI_API_KEY`). The project `.envrc` retrieves secrets
through GPG. If `direnv exec` fails because the sandbox cannot access
`~/.gnupg`, `gpg-agent`, or `keyboxd`, rerun the presence check and pipeline
with the required sandbox escalation. Do not read `.envrc`, expose decrypted
values, or ask the user to paste a key into chat.

Before resuming at `images`, compare `prompt_provider` in `task7-prompts.yaml`
with the selected image provider. If they differ, regenerate task7 for the
selected provider first; do not merely relabel prompts that have not been
tuned against that provider's guidance.

Common error patterns:
- `Error: Unknown image preset: 'foo'` — typo; the message includes a "did you mean" suggestion and the available names
- `Error: Source file not found` — wrong source path
- `API key required for <provider>` — retry via `direnv exec .` after a
  no-output presence check; if GPG is sandbox-blocked, request escalation
- `ContentBlockedError` — content safety filter, may need prompt adjustment
- `APIError` / `429` — rate limiting, suggest reducing concurrency
- `ValidationError` — corrupted intermediate output; re-run from that task (`--from <task>`) or fix it with `/edit-output`. `--force` does not help here: it only affects prompt/image files in concurrent mode

### Step 6: Post-Run Status

```bash
uv run polyptych validate $OUTPUT_DIR --json
```

Report which tasks completed, any validation failures, image count vs expected,
and the suggested next action.

## Notes

- Explicit CLI flags always beat presets, so `--quality high --image-preset openai-low`
  yields openai @ high (not low).
- Pipeline presets and image presets set disjoint key sets (pipeline behavior vs. image settings), so the two never conflict with each other.
- Boolean flags from presets are additive only — a preset can enable `--critique`,
  not disable a flag the user passed.
- The legacy per-variant just targets (`polyptych-gem`, `polyptych-low`, etc.) have
  been removed; everything routes through `gen` now.
