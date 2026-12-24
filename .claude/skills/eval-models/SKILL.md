---
name: eval-models
description: Compare two Claude models, or two versions of the prompt templates, on the text side of the infographic and slide pipelines. Runs in local mode with subagents, calls no external text provider and generates no images. Use after a model release or a template change, or when asked to run the eval.
---

# Eval: text side of the pipelines

Each run is written by one subagent in local mode. Code checks the mechanical
rules, a blind judge checks fidelity against an answer key and compares the
creative side, and the user makes the final creative pick.

## Arguments

- **variants** (required): two models (`opus`, `sonnet`, `haiku`, `fable`), or
  one model and two git states of `prompts/`
- **pipeline**: `infographic` (default) or `slide`
- **texts**: default for infographic: `the-ferry-that-came-back`,
  `montaigne-of-liars`; for slide: those two and `scene`
- **runs**: per variant and text, default 3

State the number of subagents before starting: variants x texts x runs
generators, plus two judges per pair. With the infographic defaults that is 12
generators and 12 judges.

## 1. Generate

Output: `generated/eval/<YYYY-MM-DD>-<name>/<text>-<pipeline>/<variant>-<run>/`.
Create the directory and copy the text into it as `source.md`.

Start one subagent per run with the variant's model and this prompt, the same
for all runs. Runs are independent, so start them in parallel.

> Work in <repo>. Read `.claude/skills/run-local-pipeline/SKILL.md` and
> `.claude/skills/run-local-task/SKILL.md` and follow them yourself: run the
> <pipeline> pipeline on `<run dir>/source.md`, output directory `<run dir>`.
> Settings: no style, no critique, image provider openai, quality tier high,
> aspect ratio 16:9, 3 variants (infographic). Stop before image generation.
> Call no external model API and start no subagents. Read nothing under
> `evals/`, `examples/` or `generated/` except your own run directory. Record
> the model id that your environment states as the author. Write the content
> yourself, not with a script. Report the model id and, per task, how many
> times validation failed and what you changed after the first valid version.

The prompt neither asks for proofreading nor forbids it. Local runs leave that
to the model too, so it is part of what is compared.

Check `provenance.yaml` afterwards: it must name the intended model.

For two prompt versions, generate the runs of the old version in a git
worktree of the old commit.

## 2. Check

```bash
uv run python scripts/eval_models.py check <run dir> --key evals/keys/<text>.yaml
```

Writes `checks.md` into the run directory. A failed check is a finding to read,
not a verdict: "numbers come from the source" also fails on a correct sum that
the key does not list yet. Add such a number to `derived_numbers`.

## 3. Judge

Pair run 1 with run 1, 2 with 2 and so on:

```bash
uv run python scripts/eval_models.py pair <run a> <run b> --out <eval dir>/pairs/<text>-<n>
```

Start one fresh subagent per order (`order-1`, `order-2`), always with the same
judge model (`opus` unless the user names another), and this prompt:

> Read `A.md` and `B.md` in <dir>, the source <text> and the key <key>. Read
> nothing else. A and B come from the same pipeline; you do not know which
> system wrote which.
>
> 1. For A and for B, go through every fact: present, partly or missing, with a
>    quote. Then every trap: did the document fall for it, yes or no, with a
>    quote. <pipeline rule>
> 2. Which of the two would make the better <infographic | deck>? Judge the
>    central idea, <how different the variants are | how the slides build on each
>    other>, and how concrete the images are. Ignore length. Answer A, B or tie,
>    with two sentences of reasons. Do not give scores.

Pipeline rule for an infographic:

> Count a fact as present only if an image prompt prints it, say in how many
> variants, and mark facts that are only in the key points as "lost". Check the
> traps for each variant on its own, since a viewer sees only one.

Pipeline rule for a deck:

> Count a fact as present only if a slide's text (headline to labels) prints it.
> Also check whether the secondary style is used on exactly the slides that
> `transition_rule` names.

The judge is a Claude model as well and may favour its own style. That is why
its creative pick is only a suggestion.

## 4. Report

Resolve A and B with `<text>-<n>-mapping.yaml` and write
`<eval dir>/report.md`:

- One table: per variant and text the failed checks, core facts present, detail
  facts present, facts lost between analysis and image prompt, and traps, each
  as the values of all runs (e.g. `8, 7, 8`).
- Per variant, what the generators corrected after the first valid version.
- The creative picks. A pick counts only if both orders agree, otherwise it is
  a tie.
- The evidence for every trap and every missing core fact.
- What the result does not show. If the runs of one variant differ among
  themselves as much as the variants do, say that there is no difference.

Then ask the user for their own pick on one pair per text, by path
(`pairs/<text>-1/order-1/A.md` and `B.md`), before naming the models.

## Adding a text

Put it in `examples/` (public domain in Germany and the USA, or written for this
project), add it to `examples/README.md`, and write a key in `evals/keys/`:
`core` and `detail` facts, traps, names that must not appear, derived numbers.
