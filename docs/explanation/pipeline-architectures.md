# Pipeline Architectures: Infographic and Comic

This document covers the architecture of the **infographic** and **comic** pipelines and the image-generation infrastructure they share with the slide pipeline. For the slide pipeline's task structure, see [System Overview](system-overview.md) and [Task Decomposition](task-decomposition.md).

## Pipeline Comparison

| | Slide | Infographic | Comic |
|---|---|---|---|
| Steps | 8 (`task1`–`task7` + images) | 4 (`i0`–`i2` + images) | 9 (`a0`, `k0`, refs, `k1`–`k3`, `kc`, prompts, images) |
| Source type | Any text | Any text | Fiction |
| Output | Slide deck images | Single-page infographic variants | Comic-book pages |
| Parallelism | Optional concurrent image generation (`--concurrent`) | None | Optional concurrent sheets and pages (`--concurrency`) |
| Critique/refine | No | Optional on `i2` (`--critique`, off by default) | `kc`, on by default (`--skip-critique`) |

## Shared Infrastructure

### ImageBatchGenerator (image generation engine)

`src/polyptych/image_batch.py` — the single image-batch-generation engine behind every pipeline's `images` step. Each pipeline composes an `ImageBatchGenerator` with a few variation points:

- **`label`** — the item noun ("slide", "variant", "page") used in progress lines and failure reports; the output filename is always `{item_id}{suffix}` (e.g. `infographic-v1.png`).
- **`build_prompt` hook** — converts the pipeline's prompt payload into a provider-ready `ImagePrompt`. Pipeline-specific assembly lives here (e.g. attaching reference images and routing through `generate_image_with_optional_refs` when refs are present).
- **`client_factory`** — binds `_make_image_client(provider)`; concurrent mode constructs one `ImageClient` per consumer thread.

The engine owns everything the pipelines would otherwise duplicate: skip-existing checks (`{item_id}.*` glob), `--force`, per-item failure isolation (`(index, "ExceptionType: message")` capture, run continues), renaming, and generated/failed/skipped reporting. It provides three execution shapes:

1. **Sequential** (`run_sequential`) — one item at a time.
2. **Interleaved** (`run_interleaved`) — pulls N prompts from an LLM-backed generator, generates their images, then pulls the next N (slide `--interleave`).
3. **Concurrent** (`run_concurrent`) — wraps `ConcurrentPipelineEngine` (producer-consumer with a bounded queue). Work items carry resume logic: `build_preloaded_work_items` for images-only runs (prompts already on disk), `build_resumable_work_items` for full runs (skip items with prompt + image; preload prompt-only items so consumers run without an LLM call). Prompt generation stays a pipeline-supplied `produce_fn` closure.

The infographic pipeline runs sequentially — it produces only a handful of variant images, so concurrency adds little. The comic pipeline renders its pages sequentially or concurrently. The slide pipeline uses all three shapes depending on `--concurrent` / `--interleave`.

---

## Infographic Pipeline

**Purpose:** Generate single-page infographic images from any source text. Produces N design variants for selection.

### Step Sequence

| Step | Task | Description | Depends on |
|------|------|-------------|------------|
| `i0` | Content analysis | Key points, relationships, data, structural patterns | Source text |
| `i1` | Design specification | Layout, sections, color palette, visual style | I0 |
| `i2` | Image prompts | N variant prompts (default 3, range 1–5) | I0, I1 |
| `images` | Image generation | N infographic images | I2 |

When `--critique` is set, the `i2` step runs an optional critique-refine loop (`i2_critique` → `i2_refine`) before image generation. See [Critique/Refine Pattern](critique-refine-pattern.md).

### Data Flow

```
source.md
  │
  ▼
 [I0] content analysis
  │
  ▼
 [I1] design spec
  │
  ▼
 [I2] N prompt variants ──→ [images] N infographic images
       │
       └─ (optional) i2_critique → i2_refine   when --critique
```

### Key Architectural Details

**Strictly linear.** No parallelism — each step depends on all previous steps.

**Variant generation.** I2 produces `--variants` (default 3) alternative infographic prompts from the same analysis and design spec. Each variant explores a different visual approach; the user selects across them.

**Provider-aware prompts.** I2 loads provider-specific best-practice guidelines from `prompts/providers/` to optimize prompts for the target image generation provider.

**Optional critique.** Off by default. With `--critique`, I2 prompts are audited against the I0 content analysis (coverage), the I1 design spec (entity/color consistency, flow), and the rendering quality tier (text density) before the expensive image step. `--critique-rounds N` controls iteration count (default 1); refinement exits early when a round finds no critical/important issues.

**Source-agnostic.** Works on any source text — essays, technical documents, reports.

### Output

Images are named `infographic-vN.{ext}` where N is the variant number (1-indexed).

---

## Comic Pipeline

**Purpose:** Adapt a story into finished comic-book pages. Each page is one image in which the model draws the panels and letters the balloons, captions and sound effects.

### Step Sequence

| Step | Task | Description | Depends on |
|------|------|-------------|------------|
| `a0` | Cast | Characters, locations and props, each with a drawable appearance | Source text |
| `k0` | Beat count | How many beats the story warrants, and which sequences it must cover | A0 |
| `refs` | Reference sheets | One image per character, location and prop (minor ones excepted) | A0 |
| `k1` | Beats | The moments to show, with their dialogue | A0, K0 |
| `k2` | Pages | Pacing: beats into pages and panels, with a layout per page | K1 |
| `k3` | Panel script | Art and lettering per panel | A0, K1, K2 |
| `kc` | Critique | A blind read of the script, judged against the source, and a refine | A0, K1–K3 |
| `prompts` | Page prompts | Assembled in code, no LLM call | A0, K1–K3, refs |
| `images` | Pages | One image per page, with the page's sheets attached | prompts, refs |
| `edit` | Page edits | Only with `--edit`: one change to a finished page | the page image |

### Key Architectural Details

**Two branches.** `refs` depends only on `a0`, the script only on `a0` and `k0`; they meet at the page. `--force` therefore regenerates a step and what depends on it, not every later step: `--from refs --force` redraws the sheets and leaves the script alone.

**Reference sheets carry identity.** Every page is generated on its own, so nothing but the prompt and the attached images keeps a character, a room or an object the same. A page prompt lists the sheets of exactly the subjects on that page, in the order in which they are attached. A provider without reference images (xAI) gets descriptions only.

**Defaults and deviations.** `a0` describes each subject's default look, and the sheet shows that look. A panel that differs (nightclothes, an injury, daylight in a room that is usually seen at night) says so in its art description, and the page prompt tells the model that the panel wins.

**Lettering is copied, not generated.** The page prompt is assembled in code, so every balloon reaches the image model word for word as `k3` wrote it.

**Style controls the look only.** Unlike in the other pipelines, the preset's text goes to the image model. Its canonical "Style Transfer Prompt" block opens every sheet and page prompt, followed by a note that the era, places and characters are the story's.

**Blind critique.** `kc_read` sees only what a reader sees, the panels and their lettering, and reports what it could not follow. `kc_review` has the source and decides which of these items are real gaps. Unclear panels are rewritten (`kc_refine`); missing story content is reported, and added by re-running `k1`–`k3` only with `--critique-recover-coverage`.

**Failed sheets hold back the pages.** A page drawn without its sheet would have to be paid for again, so the run stops before the pages. The next run draws the missing sheets and goes on.

**Edit or redraw.** A redraw changes the whole page, so it can break what was right. `edit` sends the finished page back with one instruction and is the better choice for a small local mistake. The model draws the whole page again, so all changes to a page belong in one run: a second edit on top of the first visibly coarsens the texture. An edit exists only in the image: if the script caused the mistake, correct `k3` too, or a later redraw brings it back. Staging and layout problems need a corrected script and a redraw.

### Output

Pages are named `page-NNN.{ext}`, sheets `references/ref-<name>.{ext}`. A redrawn sheet keeps its predecessor as `ref-<name>.vN.{ext}`, an edited page as `page-history/page-NNN.vN.{ext}`.

---

## Related Documentation

- [System Overview](system-overview.md) — slide pipeline architecture
- [Critique/Refine Pattern](critique-refine-pattern.md) — detailed guide to the i2 critique loop
- [Multi-Agent Patterns](multi-agent-patterns.md) — abstract patterns (Sequential Pipeline, Generator-Critic, Fan-Out/Gather)
- [CLI Reference](../reference/cli-reference.md) — full command and flag documentation
