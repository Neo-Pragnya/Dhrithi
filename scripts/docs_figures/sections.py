"""Generated regions of docs pages: Markdown written from real runs, between two markers.

    <!-- generated: reason-code-entries -->
    ...whatever the registered @section("reason-code-entries") function returns...
    <!-- end generated: reason-code-entries -->

``build.py write`` rewrites every region from its generator; ``build.py check`` fails when a region differs from a
fresh run, names a generator that does not exist, or lacks its end marker. GitHub and the site both render the
Markdown in between as ordinary page content.
"""

from __future__ import annotations

import re
from pathlib import Path

from registry import SECTIONS

REPO = Path(__file__).resolve().parents[2]
DOCS = REPO / "docs"
BEGIN = re.compile(r"^<!--\s*generated:\s*(\S+)\s*-->\s*$")


def _end(name: str) -> str:
    return f"<!-- end generated: {name} -->"


def process(update: bool) -> tuple[int, list[str]]:
    """Check (or rewrite) every generated region under docs/; return (regions seen, problems)."""
    problems: list[str] = []
    seen = 0
    cache: dict[str, list[str]] = {}
    for md in sorted(DOCS.rglob("*.md")):
        lines = md.read_text(encoding="utf-8").split("\n")
        out: list[str] = []
        i = 0
        changed = False
        while i < len(lines):
            m = BEGIN.match(lines[i])
            out.append(lines[i])
            i += 1
            if not m:
                continue
            name = m.group(1)
            rel = md.relative_to(REPO)
            try:
                j = lines.index(_end(name), i)
            except ValueError:
                problems.append(f"{rel}: generated region {name!r} has no end marker")
                continue
            if name not in SECTIONS:
                problems.append(f"{rel}: no @section generator named {name!r}")
                out.extend(lines[i : j + 1])
                i = j + 1
                continue
            seen += 1
            if name not in cache:
                cache[name] = ["", *SECTIONS[name]().strip("\n").split("\n"), ""]
            want = cache[name]
            if lines[i:j] != want:
                if update:
                    changed = True
                else:
                    problems.append(
                        f"{rel}: generated region {name!r} differs from a fresh run (run: make docs-figures)"
                    )
            out.extend(want if update else lines[i:j])
            out.append(lines[j])
            i = j + 1
        if update and changed:
            md.write_text("\n".join(out), encoding="utf-8", newline="\n")
    return seen, problems
