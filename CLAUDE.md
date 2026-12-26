# Shared Agent Instructions

This is the canonical project guidance for both Claude Code and Codex. Codex
loads it through the repository's `AGENTS.md` entrypoint.

## Project Purpose

This project is an **essay-to-visuals generation system** with independent
pipelines — **slide** (a sectioned slide deck), **infographic** (a single-page
infographic) and **comic** (comic-book pages from a story) — backed by
multi-provider text generation with a fallback chain (Gemini, OpenAI, xAI,
Anthropic, Vertex AI) and multi-provider image generation (Gemini, OpenAI, xAI,
Vertex AI via the `pixbridge` package).

## Project Structure

```
src/
  common/                    # Shared utilities (usage logging)
  polyptych/                 # Pipelines (slide tasks 1-7, infographic i0-i2, comic a0/k0-k3/kc + refs), server/ (web UI backend)
web/                         # Web UI (React + Vite), see web/README.md
prompts/
  tasks/                     # Task prompt templates (task-01..task-07, task-i0..task-i2, task-a0, task-k0..task-k3, task-kc-*)
  style-transfer/            # Visual style presets (anime, editorial, gothic-horror, infographic, noir, period-art, sci-fi)
  providers/                 # Provider-specific best practices (gemini, openai, xai)
model_config.yaml            # Per-task LLM model tier configuration
image_model_config.yaml      # Per-provider image generation model configuration
image-presets.yaml           # Reusable image-generation presets (provider/size/aspect/quality bundles)
pipeline-presets.yaml        # Pipeline-specific behavior presets (concurrency, ...)
examples/                    # Example sources, also used by the eval
evals/keys/                  # Answer keys for the eval (see the eval-models skill)
docs/                        # Architecture, reference, how-to docs
justfile                     # Common workflow shortcuts
```

## CLI Tool

One CLI entry point: `polyptych`, with subcommands `deck` (slide), `infographic`, `comic`,
`validate`, `clean-source`, and `serve` (web UI backend, source checkout only).

For detailed subcommands, flags, pipeline task tables, environment variables,
output structure, and just targets, see **[docs/reference/cli-reference.md](docs/reference/cli-reference.md)**.

## Development

```bash
uv sync                                 # Install dependencies
uv run polyptych deck source.md         # Run full slide deck pipeline
uv run polyptych infographic source.md  # Run infographic pipeline
uv run polyptych comic story.md         # Run comic pipeline
just --list                             # Show all just targets
```

Per-task model selection is configured in `model_config.yaml`. Resolution order:
`--model` flag > `$POLYPTYCH_MODEL` env var (deprecated alias `$SLIDE_GEN_MODEL`)
> config tiers.

### Cross-repo editing (pixbridge)

The `pixbridge` package (image generation; import module `pixbridge`) is a
normal PyPI dependency — no `[tool.uv.sources]` entry. A normal `uv run`
resyncs the venv on every invocation, **clobbering any
`uv pip install -e ../pixbridge` editable install** with the PyPI version.

To test against local edits in a sibling `pixbridge` checkout:

1. Install local editable: `uv pip install -e ../pixbridge --reinstall`
2. Run with both flag and env var: `UV_NO_SYNC=1 uv run --no-sync pytest ...`
   — `--no-sync` alone isn't enough because something else still triggers a
   resync in some commands.

Alternative: temporarily add a `[tool.uv.sources]` override
`pixbridge = { path = "../pixbridge", editable = true }` and `uv sync`. Revert
before committing.

### Image-generation flags (common to all pipelines)

The image-producing subcommands (`deck`, `infographic`, `comic`) accept the same
image-generation flag set:

- `--image-preset NAME` — apply a named bundle from `image-presets.yaml`
  (provider/size/aspect-ratio/quality). Available: `gem`, `gem-2k`,
  `gem-lite`, `openai-low`, `openai-medium`, `openai-high`, `xai`, the portrait
  presets `gem-comic`, `gem-comic-low`, `openai-comic`, `openai-comic-low`, plus the
  `flare-*` / `sunburst-*` presets (see "GPT Image 2.5 presets" below)
- `--pipeline-preset NAME` — apply a named bundle from
  `pipeline-presets.yaml[<pipeline>]` (concurrency + pipeline-specific flags).
  Examples: `slide/fast`, `infographic/critique`, `comic/fast`
- `--provider {gemini,openai,xai,vertex}` — image provider. Default `gemini`.
- `--image-model` — override the image model; resolution: `--image-model` >
  `$POLYPTYCH_IMAGE_MODEL` (deprecated alias `$SLIDE_GEN_IMAGE_MODEL`) >
  `image_model_config.yaml` > provider built-in
- `--size` — output size. OpenAI GPT Image 2 / 2.5: any `WxH` divisible by 16, aspect
  ratio in `[1:3, 3:1]`, `max(W, H) ≤ 3840`, total pixels in `[655360, 8294400]` (e.g. `1024x1024`, `1536x1024`,
  `2048x1152`). Gemini: `1K` / `2K`. Invalid sizes raise a clear error.
- `--aspect-ratio {16:9,4:3,3:4,9:16,1:1}` — default `16:9` (`3:4` for comic)
- `--quality {low,medium,high,xhigh,max,auto}` — OpenAI GPT Image 2 / 2.5 only; defaults to
  `high`
- `--ref-image PATH` (repeatable) — reference image applied to every generated
  image; requires a provider that supports references (`openai`, `gemini`)
- `--output-format {png,jpeg,webp}` / `--compression N` — OpenAI GPT Image 2 / 2.5 only
- `--style PATH` — path to a style-transfer markdown preset. If a sibling image
  (`<name>.png/.jpg/.jpeg/.webp`) exists next to the `.md`, it is auto-prepended
  to the reference list (providers supporting refs only). A `<name>.thumb.webp`
  sibling is only the preview in the web UI and never a reference; it is left out
  of the wheel

**Resolution order** (highest wins): explicit CLI flag > `--pipeline-preset` >
`--image-preset` > per-pipeline defaults > built-ins.


### GPT Image 2.5 presets

`flare-{low,medium,high,xhigh,max}` and `sunburst-{low,medium,high,xhigh,max}`
select the corresponding GPT Image 2.5 model explicitly at 1536×1024.
For example, `--image-preset flare-low` or `--image-preset sunburst-high`.
Override dimensions with `--size 2048x1152`, or quality with `--quality auto`.
The `xhigh` and `max` settings require GPT Image 2.5; GPT Image 2 rejects them.
The OpenAI default, and with it the `openai-*` presets, is `gpt-image-2.5-sunburst`;
only `openai-comic-low` pins `gpt-image-2.6-sunburst`.
Pass `--image-model gpt-image-2` to use GPT Image 2. Model aliases and the
2.5 `-2026-09-08` snapshots can also be selected with `--image-model`.
Resolutions above 2560×1440 are experimental; total pixels cannot exceed 8,294,400.
See [OpenAI's size and quality rules](https://developers.openai.com/api/docs/guides/image-generation#size-and-quality-options).

These presets require polyptych 0.3.2 or newer, which pulls in pixbridge 0.2.4
or newer. Older releases reject the new model IDs and quality values.

## Workflow: use `just gen`

Prefer the unified `just gen <pipeline> ...` target over raw `uv run`:

```bash
just gen infographic sources/x.md --output-dir generated/x \
    --style prompts/style-transfer/infographic/semi-flat-vector.md \
    --image-preset openai-low
```

Run `just --list` for the full target list. See
[docs/reference/cli-reference.md](docs/reference/cli-reference.md) for details.

## Use Context7 When Available

When the Context7 MCP integration is available, use it for library/API
documentation needed during code generation, setup, or configuration. If it is
not available, use primary documentation through the tools the active agent
provides.

## Agent Skills — Autonomous Pipeline Operation

Skills enable Claude Code and Codex to operate the pipelines autonomously. The
canonical files live in `.claude/skills/` and are exposed to Codex through
`.agents/skills/`. Invoke them as `/skill-name` in Claude Code or
`$skill-name` in Codex.

**Run / orchestrate**

| Skill | Command | Purpose |
|-------|---------|---------|
| `run-pipeline` | `/run-pipeline <pipeline> <source> <output-dir> [flags]` | Execute or resume a pipeline via the correct `just` target |
| `run-local-pipeline` | `/run-local-pipeline <pipeline> <source> [output-dir] [flags]` | Run all text tasks locally (the active agent generates YAML), stopping before image generation |
| `run-local-task` | `/run-local-task <task-name> <output-dir> [--source file]` | Execute a single task locally |
| `infographic` | `/infographic <source-file> [style] [image-preset]` | One-shot infographic: runs i0–i2 locally (zero API cost), then images |
| `comic` | `/comic <source-file> [--style ...] [--image-preset ...]` | Story to comic pages: script and blind-reader critique locally, then reference sheets and pages |

**Inspect, review, iterate**

| Skill | Command | Purpose |
|-------|---------|---------|
| `check-status` | `/check-status <output-dir>` | Report which tasks are done, what's next |
| `review-regen` | `/review-regen <output-dir>` | Review images, identify issues, build selective regeneration commands |
| `trace-prompt` | `/trace-prompt <output-dir> <item-number>` | Trace an image back through the pipeline to find a visual issue's origin |
| `edit-output` | `/edit-output <output-dir> <task-name> <changes>` | Modify task YAML, validate, identify downstream tasks |

**Authoring & analysis helpers**

| Skill | Command | Purpose |
|-------|---------|---------|
| `clean-source` | `/clean-source <input-file> [flags]` | Clean PDF-converted markdown |
| `suggest-style` | `/suggest-style <source-file>` | Recommend a style-transfer preset (or propose a new one) |
| `new-style` | `/new-style <name> <brief>` | Create a new visual style transfer preset |
| `qa-test` | `/qa-test <package-name>` | Analyze test coverage gaps and write missing tests |
| `check-models` | `/check-models <provider>` | Search the web for the latest model identifiers and compare with config |
| `eval-models` | `/eval-models <variant-a> <variant-b> [pipeline]` | Compare two Claude models or prompt versions on the text tasks, blind, with subagents |

For the conceptual relationship between skill mode and the Python CLI, see
[docs/explanation/operating-modes.md](docs/explanation/operating-modes.md).

### Execution conventions

**Pipelines run unattended end-to-end.** The pipeline skills are designed to
produce a finished artifact in one shot. Do not insert a human checkpoint
between text tasks (i0/i1/i2, task1..task7) and image generation as a routine
matter — interception is the exception, reserved for QA-style development.

Cost-control decisions belong **upfront** (pick the right `--image-preset`,
`--variants`, style). Recovery from bad outputs happens **after the run** via
`/review-regen`, `/edit-output`, or re-running with adjusted flags.

**Prefer local for development.** When developing/iterating on the pipelines
(prompt edits, post-processing, validators), prefer the local skills —
`/run-local-pipeline`, `/run-local-task`, `/infographic` (text tasks) — over
external LLM/image APIs. Local runs let the active coding agent generate the task YAML directly,
so they cost nothing. Reach for the external-API path only when the work
requires it (final image generation, provider-specific behavior).

**Default providers when a real run is required.** Use **`gemini` for text** and
**`--image-preset openai-low` for images** unless told otherwise — the cheapest
combination that still exercises the real APIs.

### Reviewing generated outputs

Every pipeline writes `manifest.yaml` to its output dir capturing the resolved
run configuration: `image_provider`, `image_quality`, `image_size`,
`aspect_ratio`, `style_prompt`, `from_step`/`to_step`, `num_variants`, models,
git commit. **Always `Read` `manifest.yaml` before opening images or task
YAMLs** — the resolved settings (after argparse defaults and `just` preset
expansion) usually explain why an image looks the way it does, and they are not
recoverable from the user's command line alone. Cite the manifest's
quality/style values when explaining why an output looks the way it does.

CLI manifests preserve text attribution when resuming. `models` summarizes recorded local authors and successful API response models; `task_provenance` snapshots the per-task records from `provenance.yaml`. `configured_models` lists the current text configuration separately and does not imply those tasks ran. New CLI records include `model_source: response` and the responding provider, including fallbacks. Old CLI sidecar entries without that marker are marked `configured` and excluded from the verified model summary. Missing authors remain unknown (`models: []`); unverified old manifest model lists are retained as `legacy_models`.

The image settings, including the resolved `image_model`, describe the latest invocation. They do not establish which model generated a cached image. `usage.jsonl` remains the per-call history; task provenance records the latest successful call for each task, so critique/refine calls have their own task keys rather than pretending to identify every contributor to a rewritten artifact. Local skills must merge-update their actual author in `provenance.yaml` after each generated task. An image-only resume preserves these entries. Unknown custom manifest fields are retained.

### Validation CLI

`uv run polyptych validate <output-dir> [task-name] [--json]` — validates task
YAML outputs against Pydantic schemas. Used by skills for automated status
checking.

### Source Cleaning

`uv run polyptych clean-source <file> [--output <path>] [--dry-run]
[--keep-footnotes] [--keep-toc]` — strips PDF-to-markdown conversion artifacts
(page numbers, footnotes, TOC, broken image refs, backslash escaping). Use
before feeding PDF-converted sources into pipelines.

### Typical Agent Workflow

```
/run-local-pipeline slide sources/essay.md       # All slide text tasks locally, suggests image command
/infographic sources/essay.md                    # One-shot: i0-i2 locally + preset images (default openai-low)
/clean-source sources/thesis.md                  # Strip PDF artifacts before pipeline
/check-status generated/my-project               # What exists?
/run-local-task i0 generated/my-project --source essays/essay.md   # Run single task locally
/run-pipeline infographic essays/essay.md generated/my-project --from images   # External for images
/review-regen generated/my-project               # Review results
/edit-output generated/my-project i2 "improve prompt 3"            # Iterate
```

## Editing Prompt Templates

- The templates under `prompts/tasks/` are loaded whole as system prompts and
  run on Gemini, OpenAI, xAI, Anthropic and Vertex models, so keep them
  model-neutral. Write calm instructions that give their reason; capitalised
  pressure words (CRITICAL, MUST, NEVER) make current models over-apply a rule.
- In the slide and infographic pipelines a style preset's text reaches the text
  tasks only, never the image model. Task 7 prompts therefore spell out the
  preset's content in concrete words. The comic pipeline is the opposite: its
  prompts are assembled in code and carry the preset's canonical block verbatim.
- No test pins prompt wording, so a green test run says nothing about prompt
  quality. Check a template change with a local run (`/run-local-pipeline`), or
  compare old and new with `/eval-models` when the change is meant to improve
  quality. The eval uses Claude subagents only: no external text provider.
- When two templates contradict each other, decide from the code and the other
  templates. Git history does not help: the templates date from the initial
  commit.
- The Backlog.md block below is generated by the Backlog tool. After a Backlog
  update, check that it has not brought back instructions this file dropped.

<!-- BACKLOG.MD GUIDELINES START -->
<!-- backlog.md-instructions-version: 2.0.0 -->
## Backlog.md

This project uses Backlog.md for tasks (plans, acceptance criteria, Q&A), drafts, milestones, docs and project decisions.

- `backlog agent-instructions` — Start here for Backlog work.
- `backlog <command> --help` — Commands and options (record changes via CLI only).
<!-- BACKLOG.MD GUIDELINES END -->
