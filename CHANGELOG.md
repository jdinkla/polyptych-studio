# Changelog

All notable changes to Polyptych Studio are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- The image preset `openai-comic-low` draws with `gpt-image-2.6-sunburst`, which keeps
  characters and props more consistent than 2.5 at `low`. A page costs about four times as
  much. Pass `--image-model gpt-image-2.5-sunburst` for the old model.
- Comic page prompts forbid the even, woven texture that image models tend to lay over
  skin, walls and sky. Styles that name such a texture, for example halftone,
  hatching or canvas, do not get the ban.
- The comic page breakdown (K2) may use slanted borders, a figure breaking the frame or
  an inset panel where the story breaks the calm. The other pages keep upright panels.

## [0.8.0] - 2026-12-26

### Added

- Comic: `--edit "PAGE: INSTRUCTION"` changes one thing on a finished page and keeps
  the rest, with the image settings of the last run. The previous page is kept in
  `page-history/`, and `page-edits.yaml` records the edits.

### Fixed

- OpenAI images no longer come out partly see-through.
- `just gen` and `just comic` pass quoted arguments with spaces through unchanged.

### Changed

- Comic script prompt (`k3`): later panels repeat what has changed for good, such as a
  candle that burned out, and close-ups of hands say whose hand is on which side.
- Requires pixbridge 0.2.8. Gemini and Vertex now receive up to 14 reference images
  per request instead of 6, so crowded comic pages keep all their sheets.
- OpenAI: `--size` is now rendered exactly as given. Sizes such as `2560x1440` or
  `3840x2160` used to be replaced by the default size of their aspect ratio. Check the
  cost if you pass a large one. The bundled presets keep their dimensions.
- OpenAI: `--aspect-ratio 4:3` and `3:4` without a size now render at 1536x1152 and
  1152x1536 instead of the 3:2 and 2:3 sizes.

## [0.7.0] - 2026-12-25

### Added

- Comic pipeline: `polyptych comic story.md` adapts a story into comic-book pages
  with panels, balloons, captions and sound effects. It draws a reference sheet for
  every character, location and key object, and has the script read by a blind reader
  before the pages are rendered. Also in the web UI, and as the `/comic` skill.
- Image presets `openai-comic`, `openai-comic-low`, `gem-comic` and `gem-comic-low`
  for portrait pages, and `comic` pipeline presets.
- `polyptych validate` checks the comic's task files against each other.
- `polyptych.ext` exports the comic pipeline, its cast extraction (`run_task_a0`) and
  `build_style_block`. A downstream package that registers its own `comic` subcommand
  or tasks named `a0`, `k0` to `k3` or `kc*` has to drop them when it upgrades.

## [0.6.0] - 2026-12-25

### Added

- 73 more visual style presets under `prompts/style-transfer/`, 79 in total, with
  the new categories `gothic-horror/` and `sci-fi/`.
- Web UI for the slide and infographic pipelines with a preview page for all styles
  (`just serve`, `polyptych serve`). It runs from a source checkout and is not part
  of the PyPI package.
- `just style-thumb` generates the preview thumbnail for a style; `/new-style` runs it
  as its last step.

### Changed

- Slide decks from non-fiction sources may end on a closing slide when the source
  has no conclusion, built only from the source's own material. Fiction still ends
  where the source ends.
- The default Gemini image model is now `gemini-nano-banana-3`, replacing
  `gemini-3-pro-image`. It costs less per image, and in a side-by-side test it
  rendered a dense infographic with cleaner text. Pass
  `--image-model gemini-3-pro-image` for the previous model. Vertex keeps its model.

## [0.5.0] - 2026-12-24

### Added

- Gemini 4 models and `gemini-helium` now follow the task tier when selected as
  text models: thinking level `high` for thinking tasks, `low` for fast ones.

### Changed

- The default Gemini text model is now `gemini-helium` for both tiers, replacing
  `gemini-3.8-flash` (fast) and `gemini-3.1-pro-preview` (thinking). Vertex keeps
  its models.

## [0.4.4] - 2026-12-09

### Fixed

- Infographic runs no longer fail in I2 when the design is portrait. The I2
  prompt asked for aspect ratio `9:16`, which the schema rejected;
  `GenerationNotes.aspect_ratio` now accepts every `--aspect-ratio` choice.
- The infographic design now follows the run's aspect ratio. I1 and I2 are told
  the ratio the image is rendered at, and the recorded orientation and aspect
  ratio are set from it. Before, I1 could design a portrait page that was then
  rendered at 16:9.

## [0.4.3] - 2026-12-09

### Changed

- Default OpenAI text models are now `gpt-6.2-sol` (fast) and `gpt-6.2-astra`
  (thinking), replacing `gpt-5.6-sol` and `gpt-6-astra`. Both are cheaper than
  their predecessors. Fast tasks send reasoning effort `low` to them, because
  GPT-6.2 rejects `none`.

## [0.4.2] - 2026-12-09

### Added

- `polyptych.ext.image_presets()` returns every image preset by name, the
  core's merged with an extension's, for listing them in a UI.

### Changed

- An extension's `model_config.yaml` and `image_model_config.yaml`
  (`polyptych.ext.register_model_config_dir`) are merged over the core's key by
  key instead of replacing them as whole files. An extension lists only the
  tasks, budgets and model ids it adds or changes and inherits the rest,
  including later changes to the core's defaults. A complete extension file
  still works; its entries win.

## [0.4.1] - 2026-12-09

### Changed

- Task prompt templates and provider guides state rules plainly, with the
  reason, instead of in emphasis wording (CRITICAL, MUST, NEVER). Stale and
  contradictory instructions are gone, and the unused `task-critique.md`
  template is removed.
- Task 7 keeps tonal variation within the range the style preset and design
  system set, so a dark preset such as noir is no longer told to alternate
  with light slides. The design system's `transition_rule` decides which
  slides use the secondary style.
- Slide templates (task 6 and task 7) keep in-image text in the source's
  language, as the infographic templates already did.
- A fiction deck ends where the source ends instead of forcing a resolution
  slide; task 3 states how the slide-count formulas, bounds and short sources
  interact.

### Added

- `polyptych validate` warns when a task 6 callout runs past 25 words.
- `finalize_local_draft()` applies the CLI's task 7 post-processing (text
  elements, `full_prompt`, negative prompts, character identity locks) to a
  locally written draft. The `run-local-task` skill uses it.

### Fixed

- Keep callouts from task 4 through task 6. The allocation model had no
  `callout` field, so the value was dropped on load. A callout given as a
  plain string is accepted too.
- Pass task 2's fiction scene beats into the task 4 and task 6 user prompts.
  The templates referred to them, but the prompts did not contain them.
- Strip one pair of quotation marks that wraps a whole quote or callout, so
  it no longer renders as `""text""`.
- A task 7 draft written as the template asks (sections only) no longer fails
  validation with `full_prompt` missing.

## [0.4.0] - 2026-11-01

### Changed

- Default Anthropic text models are now Claude Sonnet 5.5 (fast) and Claude
  Opus 5.5 (thinking). The default xAI thinking model is now Grok 4.7.
- The default OpenAI image model is now `gpt-image-2.5-sunburst`, which also
  applies to the `openai-*` presets. Use `--image-model gpt-image-2` for the
  previous model.
- Send `thinking: between_tools` to Sonnet 5.5 for fast tasks, and omit the
  thinking field for Opus 5.5 and Fable 5.1. All three reject
  `thinking: disabled`. Route Grok 4.7 effort like Grok 4.6.
- Require `anthropic>=0.109`, the SDK version the Claude 5.5 request shapes
  were verified against.
- Infographic prompts (i0, i1, i2, critique, refine) now keep in-image text in
  the source's language, and give the reference entity its own bar in charts
  that span orders of magnitude. Text-density rules and the OpenAI guide cover
  the GPT Image 2.5 `xhigh` / `max` quality tiers.

### Fixed

- Accept structured replies wrapped in a markdown code fence. Claude Sonnet 5.5
  at high effort fences its JSON, which previously failed to parse.
- Apply `negative_prompts` at image-generation time for both pipelines.
  Prompts written by local skill runs skip the text-task code that folded them
  in, so their negatives were silently dropped.
- Write `debug-<Schema>.json` dumps of unparseable replies to
  `$POLYPTYCH_DEBUG_DIR` (default: `polyptych-debug` in the system temp dir)
  instead of the current working directory.

## [0.3.2] - 2026-09-11

### Fixed

- Preserve recorded local/CLI text attribution across image-only and partial
  resumes. Manifests separate configured models from recorded authors and include
  the resolved image model as run configuration. Successful text responses,
  including fallbacks, update shared task provenance; saving YAML no longer
  attributes content to an unused configured model.

### Changed

- Require pixbridge 0.2.4 or newer so the GPT Image 2.5 presets work with
  the published image provider package.
- Route Gemini 3.8 Flash reasoning effort to low for fast tasks and high for
  thinking tasks, including Vertex AI. Apply explicit GPT-5.6 Terra effort too.
- Let extensions register their model-config directory so installed wheels
  honor extension text/image model defaults and task budgets.
- Refresh text defaults to Gemini 3.8 Flash (Gemini and Vertex), GPT-5.6 Sol /
  GPT-6 Astra, Grok 4.6 (thinking), and Claude Sonnet 5 / Opus 5. Vertex's
  3.8 Flash is a short-term release; Astra API access depends on account rollout.
- Replace xAI's retiring image-quality model with `grok-imagine-image-2.0`.
- Use OpenAI completion-token limits and explicit Sol/Astra/Grok 4.6 reasoning
  effort; use adaptive thinking for Claude 5. Positive thinking budgets map to
  high effort, not exact token counts, for these models. Fast tasks disable
  thinking where supported, otherwise use low effort. Legacy model overrides
  retain their reasoning behavior.

### Added

- GPT Image 2.5 Flare and Sunburst image presets with model-specific `xhigh`
  and `max` quality options.
- **Codex repository support** — `AGENTS.md` loads the shared project guidance,
  `.agents/skills` exposes the existing agent workflows to Codex, and
  `.codex/` provides the prompt/config reviewer plus compatible safety and
  Python-formatting hooks. The shared skills and operating-mode documentation
  now use agent-neutral local-run metadata.

## [0.3.1] - 2026-07-01

### Fixed

- **`generation_notes.negative_prompts` now reaches the image providers.** No
  pixbridge provider reads the `negative_prompts` field — providers send only
  `full_prompt` — so the negatives both pipelines carefully author (style
  forbidden-elements, "no text" rules, brand-logo bans) were inert metadata.
  They are now folded into the prompt text as a single trailing `AVOID: ...`
  line at every seam that finalizes a prompt: slide task7's deterministic
  assembly (`finalize_draft`), infographic i2 generation, and the i2
  critique-refine pass (which replaces variants wholesale). The fold is
  idempotent and skips empty/blank entries; prompts without negatives are
  unchanged.

## [0.3.0] - 2026-06-30

### Added

- **`gem-lite` image preset** — an opt-in bundle targeting Google's Nano Banana 2
  Lite (`gemini-3.1-flash-lite-image`), the cheapest/fastest member of the Nano
  Banana 2 family. Resolves to `provider: gemini`, `size: 1K`, `aspect-ratio:
  16:9` with the Lite model id carried as an `image-model` override, so it works
  without touching `image_model_config.yaml` or the provider defaults. Pinned to
  1K because Lite is 1K-only. Use it via `--image-preset gem-lite` when cheap,
  high-volume image generation is needed; all defaults are unchanged.

## [0.2.1] - 2026-06-20

### Fixed

- **Image-generation failures no longer print a stack trace.** A failed
  per-image request (e.g. an OpenAI output-moderation block) already logs a
  one-line warning carrying the error; the redundant `exc_info=True` traceback
  on the `polyptych.image_batch` logger has been dropped and the error message
  folded into that warning, so the log stays a clean one-liner.
- **Resuming a run no longer crashes when `source_file` is the output dir's own
  `source.md`.** `PipelineBase.__init__` copied the source into the output
  directory unconditionally, so a resume command that passed
  `<output_dir>/source.md` (the path the first run wrote) raised
  `shutil.SameFileError` before any work ran. The copy is now skipped when the
  source and destination resolve to the same file.

## [0.2.0] - 2026-06-14

### Added

- **`polyptych.ext` extension API** — a stable, documented public surface for
  building additional pipelines on top of the core without forking: registry
  builders (`build_output_files`/`build_models`/`build_step_deps`), the core
  task-spec list (`CORE_TASK_SPECS`) and `task_spec`/`TaskSpec` primitives, the
  `PipelineRunConfig` base and option mixins, the preset lookup tables, prompt
  loaders, the slide/infographic pipeline mixins, and the CLI arg-adders,
  command handlers, and `build_parser`. Re-exports existing internals under
  stable names; no behavior change.

### Fixed

- **Packaged data is now bundled into the wheel.** The config YAMLs
  (`model_config.yaml`, `image_model_config.yaml`, `image-presets.yaml`,
  `pipeline-presets.yaml`) and the `prompts/` tree are force-included under
  `polyptych/_data/`, and the loaders resolve them via
  `polyptych._datafiles.data_root` (bundled dir for wheel installs, repo root
  for editable/source checkouts). A plain `pip install polyptych` previously
  failed at runtime with `model_config.yaml not found` / `Prompts directory not
  found` because the wheel shipped only `.py` modules.

## [0.1.0] - 2026-06-14

First open-source release.

### Added

- **Slide pipeline** (`polyptych deck`) — essay → sectioned slide deck via text
  tasks `task1`→`task7` plus image generation.
- **Infographic pipeline** (`polyptych infographic`) — essay → single-page
  infographic(s) via text tasks `i0`→`i2` plus image generation, N variants.
- Multi-provider text generation with a fallback chain (Gemini, OpenAI, xAI,
  Anthropic, Vertex AI) and multi-provider image generation via
  [`pixbridge`](https://pypi.org/project/pixbridge/).
- `polyptych validate` and `polyptych clean-source` subcommands.
- Reusable configuration: `model_config.yaml`, `image_model_config.yaml`,
  `image-presets.yaml`, `pipeline-presets.yaml`, and style-transfer presets.
- Agent skills under `.claude/` for autonomous pipeline operation.
