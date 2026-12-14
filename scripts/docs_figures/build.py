#!/usr/bin/env python3
"""Regenerate or check every docs figure, walkthrough, explainer data file and generated docs region from real runs.

    python scripts/docs_figures/build.py write            # figures, walkthroughs, explainer data (make docs-figures)
    python scripts/docs_figures/build.py check            # regenerate into a temp folder, fail on any difference
                                                          #   and re-run every walkthrough command (make docs-figures-check)
    python scripts/docs_figures/build.py capture [ID...]  # re-run walkthrough sessions and record their real output
    python scripts/docs_figures/build.py examples [--update]   # run examples/ and the checked doc blocks
    python scripts/docs_figures/build.py list             # what is registered

Run it with a Python that has dhrithi installed. Standard library only, plus dhrithi.
"""

from __future__ import annotations

import filecmp
import importlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import checker  # noqa: E402
import flows  # noqa: E402
import sections  # noqa: E402
from palette import check_palette  # noqa: E402
from realdata import check_data  # noqa: E402
from registry import EXPLAINERS, FIGURES, SECTIONS  # noqa: E402

import examples  # noqa: E402

REPO = HERE.parents[1]
FIG_DIR = Path("docs/assets/figures")
FLOW_DIR = Path("docs/assets/flows")
DATA_DIR = Path("website/src/data")


def load_generators() -> None:
    for pattern in ("fig_*.py", "explain_*.py", "ev_*.py"):
        for mod in sorted(HERE.glob(pattern)):
            importlib.import_module(mod.stem)


def dump_json(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False, sort_keys=False) + "\n"


def write_all(root: Path) -> list[str]:
    """Write every output under ``root`` (the repository, or a temp folder for the check)."""
    problems: list[str] = []
    for name, fn in sorted(FIGURES.items()):
        svg = fn()
        problems.extend(checker.check_svg(svg, f"figure {name}", kind="figure"))
        out = root / FIG_DIR / f"{name}.svg"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(svg, encoding="utf-8", newline="\n")
    for _path, spec in flows.load_specs():
        svg = flows.render(spec)
        problems.extend(checker.check_svg(svg, f"flow {spec['id']}", kind="flow"))
        out = root / FLOW_DIR / f"{spec['id']}.svg"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(svg, encoding="utf-8", newline="\n")
    for name, efn in sorted(EXPLAINERS.items()):
        out = root / DATA_DIR / f"{name}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(dump_json(efn()), encoding="utf-8", newline="\n")
    return problems


def _listing(root: Path) -> set[Path]:
    found: set[Path] = set()
    for d, pattern in ((FIG_DIR, "**/*.svg"), (FLOW_DIR, "**/*.svg"), (DATA_DIR, "**/*.json")):
        found.update(p.relative_to(root) for p in (root / d).glob(pattern))
    return found


def check() -> list[str]:
    problems = check_palette() + check_data() + sections.process(update=False)[1]
    for _path, spec in flows.load_specs():
        problems.extend(flows.compare(spec))
    with tempfile.TemporaryDirectory(prefix="dhrithi-figures-") as tmp:
        root = Path(tmp)
        problems.extend(write_all(root))
        fresh, committed = _listing(root), _listing(REPO)
        for rel in sorted(fresh - committed):
            problems.append(f"{rel} is not committed (run: make docs-figures)")
        for rel in sorted(committed - fresh):
            problems.append(f"{rel} has no generator (delete it, or register its generator)")
        for rel in sorted(fresh & committed):
            if not filecmp.cmp(root / rel, REPO / rel, shallow=False):
                problems.append(f"{rel} differs from a fresh run (run: make docs-figures)")
    return problems


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "check"
    load_generators()
    if cmd == "write":
        problems = check_palette() + write_all(REPO)
        regions, region_problems = sections.process(update=True)
        problems += region_problems
        print(
            f"figures: {len(FIGURES)}  walkthroughs: {len(flows.load_specs())}  explainer data: {len(EXPLAINERS)}"
            f"  generated regions: {regions}"
        )
    elif cmd == "check":
        problems = check()
        if not problems:
            print(
                f"docs figures: {len(FIGURES)} figures, {len(flows.load_specs())} walkthroughs, "
                f"{len(EXPLAINERS)} explainer data files and {len(SECTIONS)} generated sections match fresh runs"
            )
    elif cmd == "capture":
        wanted = set(argv[1:])
        for path, spec in flows.load_specs():
            if not wanted or spec["id"] in wanted:
                flows.capture(path, spec)
                print(f"captured {path.relative_to(REPO)}")
        problems = []
    elif cmd == "examples":
        problems = examples.check(update="--update" in argv)
        if not problems:
            print(
                f"examples: {len(examples.example_files())} examples and every checked doc block match"
            )
    elif cmd == "list":
        print("figures:", *sorted(FIGURES), sep="\n  ")
        print("walkthroughs:", *(s["id"] for _p, s in flows.load_specs()), sep="\n  ")
        print("explainers:", *sorted(EXPLAINERS), sep="\n  ")
        print("sections:", *sorted(SECTIONS), sep="\n  ")
        problems = []
    else:
        print(__doc__)
        return 2
    for p in problems:
        print(p)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
