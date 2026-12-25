---
name: run-local-task
description: Execute a pipeline task locally (the active coding agent generates YAML instead of calling an external LLM)
---

# Local Task Execution — Active Agent as the LLM

## Role

You execute a pipeline task yourself — reading the prompt template, source essay, and dependency outputs, then generating structured YAML that conforms to the task's Pydantic schema. This avoids external API calls for tasks you can handle directly.

## Arguments

Parse from `$ARGUMENTS`:
- **task-name**: The task to execute (e.g., `task1`, `task3`, `i0`, `i1`, `i2`)
- **output-dir**: Path to the output directory
- **--source** (optional): Path to the source essay. If omitted, look for `source.md` in the output dir, or read `manifest.yaml` to find the source path.

If required arguments are missing, ask for them.

## Task Registry

This maps each task to its prompt template, Pydantic model class, output filename, and dependencies.

### Slide Pipeline

| Task | Prompt File | Model Class | Output File | Dependencies |
|------|-------------|-------------|-------------|--------------|
| task1 | `prompts/tasks/task-01-genre-classification.md` | `Task1Output` | `task1-genre.yaml` | — |
| task2 | `prompts/tasks/task-02-source-analysis.md` | `Task2Output` | `task2-analysis.yaml` | task1 |
| task3 | `prompts/tasks/task-03-structure-planning.md` | `Task3Output` | `task3-structure.yaml` | task1, task2 |
| task4 | `prompts/tasks/task-04-content-allocation.md` | `Task4Output` | `task4-content.yaml` | task1, task2, task3 |
| task5 | `prompts/tasks/task-05-visual-design.md` | `Task5Output` | `task5-design.yaml` | task1, task2, task4 |
| task6 | `prompts/tasks/task-06-slide-specification.md`, or its genre variant (see below) | `Task6Output` | `task6-slides.yaml` | task1, task2, task3, task4, task5 |
| task7 | `prompts/tasks/task-07-image-generation.md` | `Task7Draft`, finalized to `Task7Output` (see Notes) | `task7-prompts.yaml` | task1, task5, task6 (task2 too for fiction: character canon) |

Task 6 picks its template by the `genre` in `task1-genre.yaml`: the code
(`load_task_prompt(6, genre=...)` in `src/polyptych/prompt_loader.py`) tries
`prompts/tasks/task-06-slide-specification-<genre>.md` first and falls back to
the base template. The only variant today is
`task-06-slide-specification-fiction.md`, so fiction sources use it and every
other genre uses `task-06-slide-specification.md`.

### Infographic Pipeline

| Task | Prompt File | Model Class | Output File | Dependencies |
|------|-------------|-------------|-------------|--------------|
| i0 | `prompts/tasks/task-i0-analysis.md` | `TaskI0Output` | `task-i0-analysis.yaml` | — |
| i1 | `prompts/tasks/task-i1-design.md` | `TaskI1Output` | `task-i1-design.yaml` | i0 |
| i2 | `prompts/tasks/task-i2-prompts.md` | `TaskI2Output` | `task-i2-prompts.yaml` | i0, i1 |

## Process

### Step 1: Locate the Source Essay

Find the source essay in this order:
1. `--source` argument if provided
2. `$OUTPUT_DIR/source.md` — many pipelines copy the source here
3. `$OUTPUT_DIR/manifest.yaml` → read the `source` field for the original filename
4. Ask the user

### Step 2: Read the Prompt Template

Read the prompt template from `prompts/tasks/<prompt-file>.md` per the task registry above. For task6, read `task1-genre.yaml` first to pick the template.

This is the **system prompt** that the external LLM would receive. It describes the task objectives, constraints, and expected output format.

### Step 3: Read the Task Implementation

Read the corresponding task Python file from `src/polyptych/tasks/task_*.py` to understand:
- How the **user prompt** is constructed (what context is injected)
- What additional formatting or instructions are added beyond the prompt template
- Any special handling (e.g., genre-specific prompt variants for task6)

This tells you exactly what information the LLM receives. Replicate that context.

### Step 4: Read Dependencies

For each dependency listed in the task registry, read the corresponding YAML file from the output directory. These are injected into the user prompt by the task implementation.

If a dependency is missing, report it and stop — the task can't run without its inputs.

### Step 5: Read the Pydantic Model

Read the model class definition from `src/polyptych/models/slide.py` for slide
tasks, `src/polyptych/models/infographic.py` for infographic tasks, and `cast.py` (a0)
or `comic.py` (k0 to kc) for comic tasks.
`src/polyptych/models/__init__.py` re-exports the public classes; follow the
import to the defining module when locating a schema. Inspect:
- Required fields and their types
- Nested model structures
- Field descriptions and constraints (min/max values, string patterns)
- Optional fields

### Step 6: Generate the Output

With all context assembled (system prompt + source essay + dependency outputs + schema), generate the task output as structured YAML.

Rules for the output:
- Valid YAML that conforms to the Pydantic model, with the model's field names
- Respect all constraints (list lengths, value ranges, enum values)
- Match the quality expectations described in the prompt template
- For list fields, generate the expected number of items (e.g., if the task says "one per slide", match the slide count)

### Step 7: Save

Write the YAML to `$OUTPUT_DIR/<output-file>` as specified in the task registry,
creating the directory first if needed (`mkdir -p $OUTPUT_DIR`). The validator
in Step 9 reads the file from disk, so it has to be written before it can be
checked.

### Step 8: Apply the CLI's Post-Processing

The CLI fills some fields in code after the model answers: word counts, which
a model cannot make reliably, and the assembled task7 prompts. A local run has
to do the same, or the output validates but lacks data the CLI would have
written. The fields, per
`src/polyptych/tasks/`:

| Task | Filled in code after the model answers | Local action |
|------|------------------------------------------|--------------|
| task2 | `structural_analysis.sections[].word_count` (words in the section's paragraph range) | run the snippet below |
| task4 | `allocations[].body_text.original_text_start` (first 80 characters of the earliest source paragraph) and `compression_applied` (source words / summary words, 2 decimals) | run the snippet below |
| task7 | `text_elements`, `full_prompt`, negatives folded into `full_prompt`, character identity locks, `prompt_provider` | `finalize_local_draft()` (see Notes) |
| i2 | each variant's `negative_prompts` folded into `full_prompt` | none: the image stage folds them again for local YAML |
| task1, task3, task5, task6, i0, i1 | nothing | none |

Do not compute `word_count` or `compression_applied` yourself; leave them out
and run this after writing task2 or task4. It repeats the code of
`run_task_02` / `run_task_04`, is safe to run again, and only touches the files
that exist:

```bash
uv run python - "$OUTPUT_DIR" "$SOURCE" <<'EOF'
import sys
from pathlib import Path

import yaml

from polyptych.models import Task2Output, Task4Output
from polyptych.text_utils import dump_yaml, parse_paragraphs

out, source = Path(sys.argv[1]), Path(sys.argv[2])
paragraphs = parse_paragraphs(source.read_text())


def words(numbers):
    return sum(len(paragraphs.get(n, "").split()) for n in numbers)


task2 = out / "task2-analysis.yaml"
if task2.exists():
    data = Task2Output.model_validate(yaml.safe_load(task2.read_text()))
    for section in data.structural_analysis.sections:
        section.word_count = words(section.paragraphs)
    task2.write_text(dump_yaml(data))

task4 = out / "task4-content.yaml"
if task4.exists():
    data = Task4Output.model_validate(yaml.safe_load(task4.read_text()))
    for alloc in data.allocations:
        body = alloc.body_text
        if body and body.source_paragraphs:
            start = paragraphs.get(min(body.source_paragraphs))
            if start:
                body.original_text_start = start[:80]
            source_words = words(body.source_paragraphs)
            summary_words = len(body.summary.split())
            body.compression_applied = (
                round(source_words / summary_words, 2)
                if source_words and summary_words
                else None
            )
    task4.write_text(dump_yaml(data))
EOF
```

If `run_task_02` or `run_task_04` changes its post-processing, follow the code
rather than this snippet.

### Step 9: Validate

Run schema validation on the saved output:

```bash
uv run polyptych validate $OUTPUT_DIR $TASK_NAME
```

If validation fails, read the error message, fix the YAML, and try again.

Then record the task's author (see "Persist local authorship" below).

### Step 10: Report

After saving, report:
- Task name and output file path
- Brief summary of what was generated (e.g., "Generated genre classification: analytical_critique")
- Validation status
- What to run next (the next task in the pipeline sequence)

## Quality Guidance

**Tasks that work well locally** (structured, schema-driven, shorter reasoning chains):
- `task1` — Genre classification (short, categorical)
- `task3` — Structure planning (builds on task1+task2)
- `task5` — Visual design specification
- `task7` — Image prompt generation
- `i0` — Content analysis
- `i1` — Design specification
- `i2` — Image prompt generation
- `a0`, `k0`–`k3` — the comic script (the `kc` critique needs an isolated subagent, see the `/comic` skill)
- `i2_critique` / `i2_refine` — the infographic prompt self-audit (no output file of their own; the refine step fixes `task-i2-prompts.yaml` in place, see the `/infographic` skill, Step 4.5)

**Tasks that are harder locally** (require deep analysis, long-form reasoning):
- `task2` — Source analysis (deep reading comprehension)
- `task4` — Content allocation (complex mapping)
- `task6` — Slide specification (detailed per-slide content)

For harder tasks, consider whether external LLM execution via `/run-pipeline` might produce better results. It's always the agent's choice.

## Notes

- The YAML must use the exact field names from the Pydantic model, not the prompt template's natural language descriptions
- If the prompt template references "sections" but the model uses "slides", use "slides"
- For tasks with critique/refine cycles, you can run the base task locally and optionally self-critique before saving
- For image-prompt tasks (task7, i2): read `prompts/providers/<provider>-best-practices.md` for the intended image provider and apply it while writing the prompts. For `task7`, also set the top-level `prompt_provider: <provider>` field in `task7-prompts.yaml` — the CLI warns at image time when the actual provider differs from the recorded one
- `task7` is written in two steps, as in the CLI. First write `task7-prompts.yaml` as a `Task7Draft`, the shape the template asks for: per slide `slide_number` and an `image_prompt` holding `sections` (with `text_elements: null`) and `generation_notes`, and no `full_prompt`. Then let the pipeline's own code finish it: `uv run python -c "from polyptych.tasks.task_07_prompts import finalize_local_draft; finalize_local_draft('$OUTPUT_DIR', provider='<provider>')"`. That injects the text elements (headline, body, quote, callout with the design system's treatment), assembles `full_prompt`, folds in the negative prompts, appends missing character identity locks, and stamps `prompt_provider`. Validate after this step: `polyptych validate` checks `Task7Output`, so the draft alone fails with `full_prompt` missing. Do not assemble `full_prompt` or text elements by hand; hand copies drift from the sections
- Fiction slide pipeline: `task2` emits `character_canon` (canonical per-character visual descriptions); `task6` must use those exact names in `characters_in_frame`; `task7` must embed each in-frame character's canonical description verbatim on every slide (see the run-local-pipeline skill, "Fiction Character Canon")
- Maintain `manifest.yaml` in the output dir: if none exists, create one with `pipeline`, `mode: local`, `timestamp` (UTC ISO-8601), `git_commit` (short hash), `source` (basename), `models: agent-local`, plus `style_prompt` when applicable and `tasks_completed: [<this task>]` (field template in the run-local-pipeline skill, Step 4). If one exists, add the task to `tasks_completed` and refresh `timestamp`/`git_commit`. CLI resumes refresh media settings while preserving the recorded text authors.

### Persist local authorship

After each generated or refined text task, merge-update its actual author through the core helper (preserves skipped tasks):

```python
from pathlib import Path
from polyptych.ext import record_task_provenance
record_task_provenance(Path(output_dir), task, mode="local", model=local_model_id)
```

Use the active generating model ID for `local_model_id`, such as `gpt-6-astra`. CLI image resumes retain this attribution in `models` and `task_provenance`; `configured_models` is only configuration.
