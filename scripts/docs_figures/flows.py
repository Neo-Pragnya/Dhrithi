"""Terminal walkthroughs from real runs: spec -> run -> compare -> animated SVG (via the vendored term_flow).

A spec is ``scripts/docs_figures/flows/<id>.json``:

    {
      "id": "first-run",                         # writes docs/assets/flows/first-run.svg
      "title": "Install and first run",
      "subtitle": "Five real commands on the files in examples/data",
      "rows": 18,                                # visible terminal rows
      "files": {"requirements.json": "examples/data/requirements.json"},   # copied into the empty run folder
      "steps": [{"title": "Compile", "text": "requirement set -> contract bundle"}, ...],
      "session": [
        {"cmd": "dhrithi --version", "step": 0,
         "output": ["dhrithi 0.1.0"], "exit": 0},                         # filled in by `build.py capture`
        {"cmd": "dhrithi validate bad.json", "step": 1, "show_exit": true,
         "keep": [[0, 12]],                                               # optional: lines shown, [start, end)
         "output": [...], "exit": 1}
      ]
    }

``output`` and ``exit`` are what the command really printed (stdout and stderr together) and its exit status.
``build.py capture`` fills them by running the session; ``build.py check`` runs it again and fails on any
difference, so a walkthrough can never show output the package does not print. ``keep`` trims what is drawn
(an elision line says how many lines are hidden); ``show_exit`` adds a ``# exit N`` narration line.

Each session runs in a fresh empty folder holding only ``files``, with ``NO_COLOR=1 COLUMNS=100``, a PATH that
starts with the folder of the running Python (so ``dhrithi`` and ``python`` are the ones under test), and
``/bin/sh -c`` per command, in order (later commands see earlier commands' files).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import term_flow
from palette import TERM_THEME

REPO = Path(__file__).resolve().parents[2]
SPECS = Path(__file__).resolve().parent / "flows"


def load_specs() -> list[tuple[Path, dict[str, Any]]]:
    out = []
    for p in sorted(SPECS.glob("*.json")):
        spec = json.loads(p.read_text(encoding="utf-8"))
        if spec.get("id") != p.stem:
            raise SystemExit(f"{p}: id {spec.get('id')!r} must equal the file name {p.stem!r}")
        out.append((p, spec))
    return out


def run_env() -> dict[str, str]:
    bindir = str(Path(sys.executable).parent)
    env = {
        "PATH": os.pathsep.join([bindir, "/usr/bin", "/bin"]),
        "NO_COLOR": "1",
        "COLUMNS": "100",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONHASHSEED": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
        "HOME": str(Path.home()),
    }
    return env


def run_session(spec: dict[str, Any]) -> list[tuple[list[str], int]]:
    """Run every command of a spec in a fresh folder; return (output lines, exit status) per command."""
    results: list[tuple[list[str], int]] = []
    with tempfile.TemporaryDirectory(prefix="dhrithi-flow-") as tmp:
        work = Path(tmp)
        for dest, src in sorted(spec.get("files", {}).items()):
            source = REPO / src
            target = work / dest
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(
                    source, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
                )
            else:
                shutil.copyfile(source, target)
        env = run_env()
        for entry in spec["session"]:
            cmd = entry["cmd"]
            if not cmd:
                results.append(([], 0))
                continue
            proc = subprocess.run(
                ["/bin/sh", "-c", cmd],
                cwd=work,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                timeout=300,
            )
            text = (proc.stdout + proc.stderr).replace(tmp, "<tmp>")
            lines = text.splitlines()
            results.append((lines, proc.returncode))
    return results


def capture(path: Path, spec: dict[str, Any]) -> None:
    """Run the session and write the real output and exit status into the spec file."""
    for entry, (lines, code) in zip(spec["session"], run_session(spec), strict=True):
        if entry["cmd"]:
            entry["output"] = lines
            entry["exit"] = code
    path.write_text(
        json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )


def compare(spec: dict[str, Any]) -> list[str]:
    """Differences between the spec's recorded output and a fresh run (empty: they agree)."""
    problems = []
    for i, (entry, (lines, code)) in enumerate(
        zip(spec["session"], run_session(spec), strict=True)
    ):
        if not entry["cmd"]:
            continue
        if entry.get("output") != lines or entry.get("exit") != code:
            want = entry.get("output")
            first = next(
                (j for j, (a, b) in enumerate(zip(want or [], lines, strict=False)) if a != b),
                min(len(want or []), len(lines)),
            )
            problems.append(
                f"flow {spec['id']} command {i} ({entry['cmd']!r}): recorded exit {entry.get('exit')}, "
                f"got {code}; first difference at line {first}: "
                f"recorded {(want or [''])[first : first + 1]!r}, got {lines[first : first + 1]!r}"
            )
    return problems


def _elided(n: int) -> dict[str, str]:
    return {"text": f"  ⋯ {n} {'line' if n == 1 else 'lines'} not shown", "tone": "muted"}


def term_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """The term_flow spec drawn from a checked spec: trims to ``keep`` and adds exit narration."""
    session = []
    for entry in spec["session"]:
        out: list[Any] = []
        lines: list[str] = entry.get("output", [])
        keep = entry.get("keep")
        if keep:
            shown = 0
            for start, end in keep:
                if start > shown:
                    out.append(_elided(start - shown))
                out.extend(
                    {"text": ln, "tone": entry.get("tone", "plain")} for ln in lines[start:end]
                )
                shown = end
            if shown < len(lines):
                out.append(_elided(len(lines) - shown))
        else:
            out.extend({"text": ln, "tone": entry.get("tone", "plain")} for ln in lines)
        if entry.get("show_exit"):
            code = entry.get("exit", 0)
            out.append({"text": f"# exit {code}", "tone": "ok" if code == 0 else "warn"})
        session.append(
            {
                k: v
                for k, v in {
                    "cmd": entry["cmd"],
                    "step": entry.get("step"),
                    "out": out,
                    "pause": entry.get("pause"),
                    "note": entry.get("note"),
                }.items()
                if v is not None
            }
        )
    return {
        "id": spec["id"],
        "title": spec["title"],
        "subtitle": spec.get("subtitle"),
        "width": spec.get("width", 1000),
        "term_ratio": spec.get("term_ratio", 0.66),
        "font_size": spec.get("font_size", 14),
        "rows": spec.get("rows", 18),
        "hold": spec.get("hold", 5.0),
        "terminal_title": spec.get("terminal_title", "zsh — dhrithi"),
        "theme": TERM_THEME,
        "steps": spec["steps"],
        "session": session,
    }


def render(spec: dict[str, Any]) -> str:
    ts = term_spec(spec)
    if ts["subtitle"] is None:
        del ts["subtitle"]
    return term_flow.render(ts) + "\n"
