"""The inputs figures and explainers share with the checked examples (examples/data/), and small helpers.

Figures read the same files the examples read, so a figure, an example and a walkthrough on one page show the
same document, digest and status.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "examples" / "data"


def text(name: str) -> str:
    """Raw text of ``examples/data/<name>`` (byte for byte, for digest demonstrations)."""
    return (DATA / name).read_text(encoding="utf-8")


def load(name: str) -> dict[str, Any]:
    """A fresh parsed copy of ``examples/data/<name>``."""
    value: dict[str, Any] = json.loads(text(name))
    return value


def compact(value: Any) -> str:
    """One-line JSON with a space after separators (how the docs print small records)."""
    return json.dumps(value, separators=(", ", ": "), ensure_ascii=True)


def check_data() -> list[str]:
    """examples/data/contract.json must be what `dhrithi compile requirements.json --release guide-r7` writes."""
    import dhrithi

    bundle = dhrithi.compile_contract(load("requirements.json"), "guide-r7").bundle
    want = json.dumps(bundle, indent=2, sort_keys=True) + "\n"
    problems = []
    if text("contract.json") != want:
        problems.append("examples/data/contract.json differs from compiling requirements.json")
    pairs = (
        ("requirements.json", "receipt.json"),
        ("requirements-three-rules.json", "receipt-partial.json"),
    )
    for req, receipt in pairs:
        digest = dhrithi.compile_contract(load(req), "guide-r7").bundle_sha256
        if load(receipt)["bundle_sha256"] != digest:
            problems.append(f"examples/data/{receipt} does not name the bundle compiled from {req}")
    return problems
