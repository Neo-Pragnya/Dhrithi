"""The reason-code finder: every code, produced for real by examples/reason_codes.py.

The example holds one case per code (its trigger and fix in the docstring). This module runs every case and
records what Dhrithi said, so the finder on the site, the reference page and the example's expected output all show
the same real messages.
"""

from __future__ import annotations

import importlib.util
import inspect
import textwrap
from pathlib import Path
from types import ModuleType
from typing import Any

from registry import explainer, section
from svgkit import expect

import dhrithi

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "reason_codes.py"
CLASS_FAMILY = {cls.__name__: fam for fam, cls in dhrithi.errors.FAMILIES.items()}


def load_cases() -> ModuleType:
    spec = importlib.util.spec_from_file_location("reason_codes", EXAMPLE)
    expect(spec is not None and spec.loader is not None, "examples/reason_codes.py loads")
    assert spec is not None and spec.loader is not None  # noqa: S101 - narrowing after expect()
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def case_body(case: Any) -> str:
    """The case function's code without its def line and docstring: the minimal input that produces the code."""
    lines = textwrap.dedent(inspect.getsource(case)).split("\n")[1:]
    body = textwrap.dedent("\n".join(lines))
    doc_end = body.index('"""', 3) + 3
    return body[doc_end:].strip("\n")


def catalogue() -> list[dict[str, str]]:
    """One entry per reason code: what triggers it, the real path and message, how it reaches you, the fix."""
    mod = load_cases()
    out = []
    for case in mod.CASES:
        code, surfaced, path, message = mod.run(case)
        expect(code == case.__name__, f"{case.__name__} is produced by its case")
        trigger, fix = mod.describe(case)
        raised = [w for w in surfaced.replace(";", " ").split() if w.endswith("Error")]
        family = CLASS_FAMILY.get(raised[-1], "") if raised else ""
        out.append(
            {
                "source": case_body(case),
                "code": code,
                "family": family,
                "surfaced": surfaced,
                "trigger": trigger,
                "path": path,
                "message": message,
                "fix": fix,
            }
        )
    return out


@explainer("reason-codes")
def reason_codes() -> dict[str, Any]:
    rows = [
        [e["code"], e["family"], e["trigger"], f"{e['path']}  {e['message']}".strip(), e["fix"]]
        for e in catalogue()
    ]
    return {
        "kind": "finder",
        "title": "Reason-code finder",
        "intro": (
            "Type a code, a word from a message, or a field name, or pick a family. Every row was produced by a "
            "real call: the message column is what Dhrithi said about the input in the trigger column."
        ),
        "source": (
            f"Recorded with dhrithi {dhrithi.__version__} from examples/reason_codes.py "
            f"({len(rows)} codes) by scripts/docs_figures/explain_reasons.py."
        ),
        "columns": ["Code", "Family", "Triggered by", "Real path and message", "What to do"],
        "rows": rows,
        "filterColumn": 1,
        "codeColumns": [0, 3],
    }


FAMILY_TITLE = {
    "validation": "ValidationError",
    "compile": "CompileError",
    "unsupported_version": "UnsupportedVersionError",
    "store": "StoreError",
}


def _how(e: dict[str, str]) -> str:
    """How the code reaches a caller, from the example's "surfaced" note."""
    s = e["surfaced"]
    if s.startswith("issue in ValidationReport; "):
        call, _, cls = s.split("; ", 1)[1].partition(" raises ")
        return (
            f"an issue in a `dhrithi.validate` report; for the same input `{call}` raises `{cls}`"
        )
    if s.startswith("raises "):
        return f"`{s.split()[1]}` is raised"
    return s


@section("reason-code-entries")
def reason_code_entries() -> str:
    """One entry per code for docs/reference/reason-codes.md: trigger, minimal real input, real result, fix."""
    out = []
    for e in catalogue():
        out.append(f"### `{e['code']}`")
        out.append("")
        out.append(f"**Triggered by:** {e['trigger']}")
        out.append("")
        out.append("```python")
        out.append(e["source"])
        out.append("```")
        out.append("")
        out.append(f"**Reaches you as:** {_how(e)}. Family `{e['family']}`.")
        out.append("")
        if e["path"]:
            out.append(f"- path: `{e['path']}`")
        out.append(f"- message: `{e['message']}`")
        out.append("")
        out.append(f"**What to do:** {e['fix'][0].upper()}{e['fix'][1:]}")
        out.append("")
    return "\n".join(out)


@section("troubleshooting-codes")
def troubleshooting_codes() -> str:
    """A short entry per code for docs/learn/troubleshooting.md, grouped by exception family."""
    out = []
    entries = catalogue()
    for family, cls in FAMILY_TITLE.items():
        group = [e for e in entries if e["family"] == family]
        out.append(f"### {cls} (family `{family}`)")
        out.append("")
        for e in group:
            where = f" at `{e['path']}`" if e["path"] else ""
            expect("`" not in e["message"], "messages hold no backticks")
            out.append(f"**`{e['code']}`**{where}: `{e['message']}`")
            out.append("")
            out.append(f"{e['trigger']} {e['fix'][0].upper()}{e['fix'][1:]}")
            out.append(f"([input that produces it](../reference/reason-codes.md#{e['code']}))")
            out.append("")
    return "\n".join(out)
