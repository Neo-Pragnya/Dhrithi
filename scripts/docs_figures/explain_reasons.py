"""The reason-code finder: every code, produced for real by examples/reason_codes.py.

The example holds one case per code (its trigger and fix in the docstring). This module runs every case and
records what Dhrithi said, so the finder on the site, the reference page and the example's expected output all show
the same real messages.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

from registry import explainer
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
