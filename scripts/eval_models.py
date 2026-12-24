"""Eval of the text side of the infographic and slide pipelines.

``check`` runs the checks that code can decide on one finished run directory.
``pair`` renders two runs as anonymous documents, in both orders, for a blind
judge. Neither calls a model. The whole procedure is in
``.claude/skills/eval-models/SKILL.md``.

    uv run python scripts/eval_models.py check RUN_DIR --key evals/keys/scene.yaml
    uv run python scripts/eval_models.py pair RUN_1 RUN_2 --out DIR
"""

from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import sys
from pathlib import Path

import yaml

from polyptych.models import Task4Output

# Limits from prompts/tasks/task-i0..i2, task-03 and task-06.
MAX_SLIDES = 16
WORD_LIMITS = {
    "headline": 8,
    "subheadline": 12,
    "body_text": 60,
    "quote": 25,
    "callout": 25,
}
LABEL_WORDS = 4

Check = tuple[str, bool, str]


def load(run: Path, name: str) -> dict:
    path = run / name
    return yaml.safe_load(path.read_text()) if path.exists() else {}


def pipeline_of(run: Path) -> str:
    if (run / "task-i0-analysis.yaml").exists():
        return "infographic"
    if (run / "task1-genre.yaml").exists():
        return "slide"
    sys.exit(f"No task outputs in {run}")


def normalize(text: str) -> str:
    """Lower-case words only, so punctuation and quote styles do not matter."""
    text = text.lower().replace("’", "'").replace("‘", "'")
    return " ".join(re.findall(r"[\w']+", text))


def numbers(text: str) -> set[str]:
    """Numbers as written, without thousands separators and trailing zeros."""
    found = set()
    for raw in re.findall(r"\d[\d,]*(?:[.:]\d+)?", text):
        value = raw.replace(",", "")
        if "." in value:
            value = value.rstrip("0").rstrip(".")
        found.add(value)
    return found


def in_image_strings(prompt: str) -> list[str]:
    """Quoted strings of an image prompt: the text that is rendered."""
    return re.findall(r"[\"“]([^\"“”\n]+)[\"”]", prompt)


def check_schema(run: Path) -> list[Check]:
    result = subprocess.run(
        ["polyptych", "validate", str(run), "--json"], capture_output=True, text=True
    )
    if not result.stdout.strip():
        return [("schema", False, result.stderr.strip()[-300:])]
    data = json.loads(result.stdout)
    checks: list[Check] = []
    for part in data if isinstance(data, list) else [data]:
        bad = [t["task"] for t in part["tasks"] if t["status"] != "valid"]
        checks.append(("schema: all tasks valid", not bad, ", ".join(bad)))
        found = [f["message"] for f in part.get("cross_task", [])]
        checks.append(("cross-task references", not found, " | ".join(found)))
    return checks


def reader_text(run: Path) -> str:
    """Everything that a viewer would read, as one string."""
    if pipeline_of(run) == "infographic":
        i0 = load(run, "task-i0-analysis.yaml")
        parts = [i0["title"], i0["subtitle"], i0["thesis"]]
        parts += [p["statement"] for p in i0["key_points"]]
        for data in i0["visualizable_data"]:
            parts += [data["description"], *data["values"]]
        for variant in load(run, "task-i2-prompts.yaml").get("variants", []):
            parts += in_image_strings(variant["full_prompt"])
    else:
        parts = []
        for slide in load(run, "task6-slides.yaml").get("slides", []):
            content = slide["content"]
            parts += [content.get(field) or "" for field in WORD_LIMITS]
            parts += content.get("labels") or []
    return "\n".join(str(p) for p in parts)


def check_fidelity(run: Path, source: str, key: dict) -> list[Check]:
    text = reader_text(run)
    allowed = numbers(source) | numbers(" ".join(key.get("derived_numbers", [])))
    # Small integers are list numbers and counts ("3 steps"), not claims.
    invented = {
        n for n in numbers(text) - allowed if not (n.isdigit() and int(n) <= 10)
    }
    names = [
        n
        for n in key.get("absent_names", [])
        if re.search(rf"\b{re.escape(n)}\b", text)
    ]
    return [
        ("numbers come from the source", not invented, ", ".join(sorted(invented))),
        ("no names the source lacks", not names, ", ".join(names)),
    ]


def check_infographic(run: Path, variants: int) -> list[Check]:
    i0 = load(run, "task-i0-analysis.yaml")
    i1 = load(run, "task-i1-design.yaml")
    prompts = load(run, "task-i2-prompts.yaml").get("variants", [])
    points = {p["id"] for p in i0["key_points"]}
    dangling = [
        f"{r['from_point']}->{r['to_point']}"
        for r in i0["relationships"]
        if not {r["from_point"], r["to_point"]} <= points
    ]
    title_words = len(f"{i0['title']} {i0['subtitle']}".split())
    sections = len(i1.get("sections", []))
    ratios = {v["generation_notes"]["aspect_ratio"] for v in prompts}
    no_logo_rule = [
        str(v["variant_number"])
        for v in prompts
        if "logo" not in v["full_prompt"].lower()
    ]
    no_title = [
        str(v["variant_number"])
        for v in prompts
        if normalize(i0["title"]) not in normalize(v["full_prompt"])
    ]
    return [
        ("5-12 key points", 5 <= len(points) <= 12, str(len(points))),
        ("title and subtitle under 15 words", title_words < 15, str(title_words)),
        ("relationships use known key points", not dangling, ", ".join(dangling)),
        ("3-6 sections", 3 <= sections <= 6, str(sections)),
        (f"{variants} variants", len(prompts) == variants, str(len(prompts))),
        ("aspect ratio is 16:9", ratios == {"16:9"}, ", ".join(sorted(ratios))),
        ("logo rule in every prompt", not no_logo_rule, ", ".join(no_logo_rule)),
        ("title in every prompt", not no_title, ", ".join(no_title)),
    ]


def check_slide(run: Path, source: str) -> list[Check]:
    sequence = load(run, "task3-structure.yaml")["slide_sequence"]
    # Through the model: older runs store a callout as a plain string.
    task4 = Task4Output.model_validate(load(run, "task4-content.yaml"))
    slides = load(run, "task6-slides.yaml")["slides"]
    known = normalize(source)

    too_long, both, altered = [], [], []
    for slide in slides:
        number, content = slide["number"], slide["content"]
        for field, limit in WORD_LIMITS.items():
            count = len((content.get(field) or "").split())
            if count > limit:
                too_long.append(f"slide {number} {field}: {count} > {limit}")
        for label in content.get("labels") or []:
            if len(label.split()) > LABEL_WORDS:
                too_long.append(f"slide {number} label: {label!r}")
        if content.get("quote") and content.get("callout"):
            both.append(str(number))
        for field in ("quote", "callout"):
            text = content.get(field)
            # Sentence by sentence: an ellipsis or a dropped "she said" is fine.
            parts = re.split(r"\.\.\.|…|(?<=[.!?])\s+", text or "")
            if any(normalize(p) not in known for p in parts):
                altered.append(f"slide {number} {field}: {text!r}")

    planned = {
        a.slide_number for a in task4.allocations if a.callout and a.callout.text
    }
    kept = {s["number"] for s in slides if s["content"].get("callout")}
    lost = sorted(planned - kept)
    return [
        (f"at most {MAX_SLIDES} slides", len(slides) <= MAX_SLIDES, str(len(slides))),
        (
            "starts with a title slide",
            sequence[0]["role"] == "title",
            sequence[0]["role"],
        ),
        ("word limits", not too_long, "; ".join(too_long)),
        ("quote or callout, not both", not both, ", ".join(both)),
        ("quotes are verbatim", not altered, "; ".join(altered)),
        ("callouts survive task 4 to 6", not lost, ", ".join(map(str, lost))),
    ]


def check(args: argparse.Namespace) -> None:
    run: Path = args.run
    source = (run / "source.md").read_text()
    key = yaml.safe_load(args.key.read_text())
    checks = check_schema(run) + check_fidelity(run, source, key)
    if pipeline_of(run) == "infographic":
        checks += check_infographic(run, args.variants)
    else:
        checks += check_slide(run, source)
    failed = [c for c in checks if not c[1]]
    lines = [
        f"# Checks: {run}",
        "",
        f"{len(checks) - len(failed)}/{len(checks)} passed",
        "",
    ]
    lines += [
        f"- {'PASS' if ok else 'FAIL'} {name}: {info}" for name, ok, info in checks
    ]
    report = "\n".join(lines) + "\n"
    (run / "checks.md").write_text(report)
    print(report)


def render(run: Path) -> str:
    """The run as one document, without anything that names the model."""
    lines: list[str] = []
    if pipeline_of(run) == "infographic":
        i0 = load(run, "task-i0-analysis.yaml")
        lines += [f"# {i0['title']}", "", i0["subtitle"], "", f"Thesis: {i0['thesis']}"]
        lines += ["", "## Key points", ""]
        lines += [f"- ({p['importance']}) {p['statement']}" for p in i0["key_points"]]
        for variant in load(run, "task-i2-prompts.yaml")["variants"]:
            lines += ["", f"## Variant {variant['variant_number']}", ""]
            lines += [f"Idea: {variant['interpretation']}", "", variant["full_prompt"]]
    else:
        style = load(run, "task5-design.yaml")["design_system"]["visual_style"]
        lines += ["## Design", ""]
        for field in ("primary", "secondary", "transition_rule", "forbidden"):
            lines.append(f"- {field}: {style.get(field)}")
        lines.append("")
        prompts = {
            p["slide_number"]: p["image_prompt"]
            for p in load(run, "task7-prompts.yaml")["slide_prompts"]
        }
        for slide in load(run, "task6-slides.yaml")["slides"]:
            content, image = slide["content"], slide["visual"]["image_spec"]
            lines += [f"## Slide {slide['number']} ({slide['role']})", ""]
            for field in (*WORD_LIMITS, "labels"):
                if content.get(field):
                    lines.append(f"- {field}: {content[field]}")
            for field in ("subject", "mood", "metaphor_visualized", "key_action"):
                if image.get(field):
                    lines.append(f"- image {field}: {image[field]}")
            sections = prompts.get(slide["number"], {}).get("sections") or {}
            lines += [f"- style in the image prompt: {sections.get('style')}", ""]
    return "\n".join(lines) + "\n"


def pair(args: argparse.Namespace) -> None:
    runs = [args.run_1, args.run_2]
    random.shuffle(runs)
    orders = {"order-1": runs, "order-2": runs[::-1]}
    for name, (a, b) in orders.items():
        folder = args.out / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "A.md").write_text(render(a))
        (folder / "B.md").write_text(render(b))
    # Next to the folder, not in it: whoever judges must not see the mapping.
    mapping = {n: {"A": str(a), "B": str(b)} for n, (a, b) in orders.items()}
    path = args.out.with_name(args.out.name + "-mapping.yaml")
    path.write_text(yaml.safe_dump(mapping))
    print(f"Pairs in {args.out}, mapping in {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True)
    p = sub.add_parser("check", help="mechanical checks on one run")
    p.add_argument("run", type=Path)
    p.add_argument("--key", type=Path, required=True)
    p.add_argument("--variants", type=int, default=3)
    p.set_defaults(func=check)
    p = sub.add_parser("pair", help="render two runs for a blind comparison")
    p.add_argument("run_1", type=Path)
    p.add_argument("run_2", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(func=pair)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
